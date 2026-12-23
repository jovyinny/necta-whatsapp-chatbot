import gzip
import json
import tempfile
import unittest
from pathlib import Path

from src.crawler.result_cache import ResultCache


class MemoryRedis:
    def __init__(self):
        self.values = {}
        self.expiries = {}
        self.available = True

    def get(self, key):
        if not self.available:
            raise ConnectionError("offline")
        return self.values.get(key)

    def setex(self, key, ttl, value):
        if not self.available:
            raise ConnectionError("offline")
        self.values[key] = value
        self.expiries[key] = ttl

    def delete(self, key):
        self.values.pop(key, None)


class RedisTests(unittest.TestCase):
    def test_compressed_values_and_cache_shared_between_instances(self):
        redis = MemoryRedis()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "acsee" / "2026" / "S0001.json"
            payload = {
                "index_number": "S0001",
                "is_private": False,
                "metrics": {},
                "performance": {},
                "results": {"0001": {"subjects": ["Math"] * 100}},
            }
            first = ResultCache(redis_client=redis, cache_root=Path(folder))
            self.assertEqual(first.get_or_fetch(path, lambda: payload), payload)
            value = next(iter(redis.values.values()))
            self.assertEqual(json.loads(gzip.decompress(value)), payload)
            self.assertLess(len(value), len(json.dumps(payload)))
            path.unlink()
            second = ResultCache(redis_client=redis, cache_root=Path(folder))
            self.assertEqual(
                second.get_or_fetch(path, lambda: self.fail("should use Redis")),
                payload,
            )
            self.assertTrue(all(ttl > 0 for ttl in redis.expiries.values()))

    def test_outage_and_corrupt_values_use_disk(self):
        redis = MemoryRedis()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ftna" / "2025" / "metadata.json"
            cache = ResultCache(redis_client=redis, cache_root=Path(folder))
            cache.get_or_fetch(
                path,
                lambda: {
                    "S0001": {
                        "name": "One",
                        "url": "https://onlinesys.necta.go.tz/results/2025/ftna/results/S0001.htm",
                    }
                },
            )
            redis.available = False
            self.assertEqual(
                cache.get_or_fetch(path, lambda: self.fail("disk fallback")),
                {
                    "S0001": {
                        "name": "One",
                        "url": "https://onlinesys.necta.go.tz/results/2025/ftna/results/S0001.htm",
                    }
                },
            )
            redis.available = True
            for key in redis.values:
                redis.values[key] = b"broken"
            self.assertEqual(
                cache.get_or_fetch(path, lambda: self.fail("disk fallback")),
                {
                    "S0001": {
                        "name": "One",
                        "url": "https://onlinesys.necta.go.tz/results/2025/ftna/results/S0001.htm",
                    }
                },
            )


class LegacyCacheTests(unittest.TestCase):
    def test_legacy_metadata_can_be_read_before_url_upgrade(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ftna" / "2025" / "metadata.json"
            path.parent.mkdir(parents=True)
            path.write_text('{"S0001":{"name":"One"}}')
            cache = ResultCache(redis_client=MemoryRedis(), cache_root=Path(folder))
            self.assertEqual(
                cache.get_or_fetch(path, lambda: self.fail("legacy file present")),
                {"S0001": {"name": "One"}},
            )


class ConsistencyTests(unittest.TestCase):
    def test_refreshed_redis_result_remains_current_during_outage(self):
        with tempfile.TemporaryDirectory() as folder:
            redis = MemoryRedis()
            cache = ResultCache(redis_client=redis, cache_root=Path(folder))
            path = Path(folder) / "csee" / "2025" / "S0101.json"
            old = {
                "index_number": "S0101",
                "is_private": False,
                "metrics": {},
                "performance": {},
                "results": {
                    "0001": {
                        "sex": "F",
                        "aggt": "9",
                        "div": "I",
                        "results": {"MATH": "B"},
                    }
                },
            }
            new = {
                **old,
                "results": {
                    "0001": {
                        "sex": "F",
                        "aggt": "7",
                        "div": "I",
                        "results": {"MATH": "A"},
                    }
                },
            }
            cache.get_or_fetch(path, lambda: old)
            cache.service.set(cache.key(path), new)
            self.assertEqual(cache.get_or_fetch(path, lambda: old), new)
            redis.available = False
            self.assertEqual(cache.get_or_fetch(path, lambda: old), new)


class PSLEKeyTests(unittest.TestCase):
    def test_psle_indexes_and_schools_have_redis_keys(self):
        cache = ResultCache(redis_client=MemoryRedis())
        folder = Path("data/psle/2026")
        self.assertEqual(
            cache.key(folder / "metadata.json").name, "necta:v1:metadata:psle:2026"
        )
        self.assertEqual(
            cache.key(folder / "PS0101198.json").name,
            "necta:v1:results:psle:2026:PS0101198",
        )
