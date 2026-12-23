"""Atomic disk caching and bounded, reusable in-process search indexes."""

import json
import os
import tempfile
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import RLock
from weakref import WeakValueDictionary

from src.cache.keys import SCHOOL_METADATA, metadata_key, results_key
from src.cache.service import CacheService
from src.logger import logger

# A page that just failed is not asked for again this soon.
FAILURE_PAUSE_SECONDS = 60
# School indexes are large, so the few in use stay parsed in memory.
MEMORY_SECONDS = 300
MAX_IN_MEMORY = 6
MAX_FAILURES = 256


class ResultCache:
    def __init__(
        self,
        redis_client=None,
        cache_root=None,
        service=None,
        ttl=None,
        refresh_after=604800,
    ):
        self.ttl = ttl
        self.refresh_after = refresh_after
        self.service = service or CacheService(client=redis_client)
        self.cache_root = cache_root
        # Locks live only while requests use them, avoiding an unbounded registry.
        self._locks = WeakValueDictionary()
        self._locks_guard = RLock()
        self._indexes = OrderedDict()
        self._index_lock = RLock()
        self._memory = OrderedDict()  # path -> (value, until)
        self._failures = OrderedDict()  # path -> (error, until)
        self._refreshing = set()
        self._refresher = None
        self._state_lock = RLock()

    def lock(self, path: Path):
        key = str(path.resolve())
        with self._locks_guard:
            lock = self._locks.get(key)
            if lock is None:
                lock = RLock()
                self._locks[key] = lock
            return lock

    def read(self, path: Path):
        try:
            data = json.loads(path.read_text())
            return data if isinstance(data, dict) and data else None
        except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
            return None

    def write(self, path: Path, data: dict):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", dir=path.parent, delete=False
            ) as file:
                temporary = file.name
                json.dump(data, file)
            os.replace(temporary, path)
            self._remember(path, data)
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)

    def get_or_fetch(self, path: Path, fetch, recheck=None):
        """Memory, Redis, disk, then NECTA.

        `recheck(since)` returns newer data, or None if nothing changed. Old saved
        data is answered at once and rechecked in the background.
        """
        with self.lock(path):
            held = self._held(path)
            if held:
                return held
            key = self.key(path)
            remote = self.service.get(key) if key else None
            if remote:
                if self.read(path) != remote:
                    self.write(path, remote)
                    # Its real age is unknown, so it is due for a check.
                    self._set_age(path, self.refresh_after)
                self._remember(path, remote)
                return remote
            data = self.read(path)
            if key and key.kind == "results" and data and not key.validate(data):
                data = None
            if data is None:
                data = self._fetch(path, fetch)
                if data:
                    self.write(path, data)
            else:
                self._remember(path, data)
                if recheck and self._age(path) >= self.refresh_after:
                    self._refresh_later(path, recheck)
            if data and key and key.validate(data):
                self.service.set(key, data)
            return data

    def _fetch(self, path: Path, fetch):
        name = str(path)
        with self._state_lock:
            error, until = self._failures.get(name, (None, 0))
        if error and time.monotonic() < until:
            raise error.with_traceback(None)
        try:
            return fetch()
        except Exception as error:
            self._failed(path, error)
            raise

    def _failed(self, path: Path, error: Exception):
        with self._state_lock:
            self._failures[str(path)] = (
                error,
                time.monotonic() + FAILURE_PAUSE_SECONDS,
            )
            while len(self._failures) > MAX_FAILURES:
                self._failures.popitem(last=False)

    def _held(self, path: Path):
        with self._state_lock:
            value, until = self._memory.get(str(path), (None, 0))
        # Deleting the file is how an operator clears an entry.
        return value if time.monotonic() < until and path.exists() else None

    def _remember(self, path: Path, data: dict):
        if path.name != "metadata.json":
            return
        with self._state_lock:
            self._memory[str(path)] = (data, time.monotonic() + MEMORY_SECONDS)
            self._memory.move_to_end(str(path))
            while len(self._memory) > MAX_IN_MEMORY:
                self._memory.popitem(last=False)

    def _age(self, path: Path) -> float:
        return time.time() - path.stat().st_mtime

    def _set_age(self, path: Path, seconds: float):
        stamp = time.time() - seconds
        os.utime(path, (stamp, stamp))

    def _refresh_later(self, path: Path, recheck):
        name = str(path)
        with self._state_lock:
            _, paused_until = self._failures.get(name, (None, 0))
            if name in self._refreshing or time.monotonic() < paused_until:
                return
            self._refreshing.add(name)
            if self._refresher is None:
                self._refresher = ThreadPoolExecutor(1, thread_name_prefix="refresh")
            self._refresher.submit(self._refresh, path, recheck)

    def _refresh(self, path: Path, recheck):
        try:
            # Redis may have held the copy for up to its expiry before it was saved here.
            ttl = self.ttl or SCHOOL_METADATA.ttl
            started = time.time()
            data = recheck(path.stat().st_mtime - ttl)
            if data:
                key = self.key(path)
                with self.lock(path):
                    self.write(path, data)
                    if key and key.validate(data):
                        self.service.set(key, data)
            self._set_age(path, time.time() - started)
        except Exception as error:
            # The saved answer stays in use.
            self._failed(path, error)
            logger.warning("Could not recheck %s: %s", path.name, error)
        finally:
            with self._state_lock:
                self._refreshing.discard(str(path))

    def stop_refreshing(self):
        with self._state_lock:
            if self._refresher:
                self._refresher.shutdown(wait=False, cancel_futures=True)
                self._refresher = None
            self._refreshing.clear()

    def key(self, path: Path):
        try:
            relative = (
                path.relative_to(self.cache_root)
                if self.cache_root
                else Path(*path.parts[-3:])
            )
            exam, year, filename = relative.parts
            options = {"ttl": self.ttl} if self.ttl else {}
            return (
                metadata_key(exam, int(year), **options)
                if filename == "metadata.json"
                else results_key(exam, int(year), Path(filename).stem, **options)
            )
        except (ValueError, TypeError):
            return None

    def index(self, path: Path, build):
        with self._index_lock:
            stat = path.stat()
            version = (stat.st_mtime_ns, stat.st_size)
            key = str(path.resolve())
            cached = self._indexes.get(key)
            if cached is None or cached[0] != version:
                cached = (version, build(self.read(path)))
                self._indexes[key] = cached
            self._indexes.move_to_end(key)
            while len(self._indexes) > 16:
                self._indexes.popitem(last=False)
            return cached[1]


result_cache = ResultCache()
