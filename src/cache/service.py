"""Entry point: get(entry), set(entry, value), delete(entry), close().

Keys and TTLs come from cache.keys; values use cache.util compression.
Redis failures return a miss/False so the caller can use the disk fallback.
"""

import logging

from src.cache.keys import CacheEntry
from src.cache.util import compress_json, decompress_json

logger = logging.getLogger(__name__)


class CacheService:
    def __init__(self, client=None):
        self.client = client
        self._reported_failure = False

    @classmethod
    def from_url(cls, url: str | None):
        if not url:
            return cls()
        # Import only when Redis is configured; disk-only development stays usable.
        from redis import Redis

        return cls(
            Redis.from_url(
                url,
                decode_responses=False,
                socket_connect_timeout=1,
                socket_timeout=1,
                max_connections=12,
            )
        )

    def _failure(self):
        if not self._reported_failure:
            logger.warning("Redis cache unavailable; using disk fallback")
            self._reported_failure = True

    def get(self, entry: CacheEntry) -> dict | None:
        if self.client is None:
            return None
        try:
            raw = self.client.get(entry.name)
            self._reported_failure = False
            value = decompress_json(raw) if raw is not None else None
            return value if value is not None and entry.validate(value) else None
        except Exception:
            self._failure()
            return None

    def set(self, entry: CacheEntry, value: dict) -> bool:
        if self.client is None:
            return False
        if not entry.validate(value):
            raise ValueError(f"Invalid {entry.kind} cache payload")
        if entry.ttl <= 0:
            raise ValueError("Cache expiry must be positive")
        payload = compress_json(value)
        try:
            self.client.setex(entry.name, entry.ttl, payload)
            self._reported_failure = False
            return True
        except Exception:
            self._failure()
            return False

    def delete(self, entry: CacheEntry) -> bool:
        if self.client is None:
            return False
        try:
            self.client.delete(entry.name)
            return True
        except Exception:
            self._failure()
            return False

    def close(self):
        if self.client is not None:
            self.client.close()
