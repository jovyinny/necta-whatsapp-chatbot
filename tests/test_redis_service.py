import unittest

from test_redis_cache import MemoryRedis

from src.cache.keys import cache_key, metadata_key
from src.cache.service import CacheService
from src.cache.util import compress_json, decompress_json


class RedisServiceTests(unittest.TestCase):
    def test_key_structure_and_round_trip(self):
        self.assertEqual(
            cache_key("results", "acsee", 2026, "s0101"),
            "necta:v1:results:acsee:2026:S0101",
        )
        self.assertEqual(
            cache_key("metadata", "ftna", 2025), "necta:v1:metadata:ftna:2025"
        )
        self.assertEqual(
            decompress_json(compress_json({"name": "Shule", "count": 12})),
            {"name": "Shule", "count": 12},
        )

    def test_get_set_delete_interface(self):
        cache = CacheService(client=MemoryRedis())
        key = metadata_key("csee", 2025, ttl=60)
        self.assertTrue(
            cache.set(key, {"S0001": {"name": "One", "url": "https://example.org"}})
        )
        self.assertEqual(
            cache.get(key), {"S0001": {"name": "One", "url": "https://example.org"}}
        )
        self.assertTrue(cache.delete(key))
        self.assertIsNone(cache.get(key))


class RegistryTests(unittest.TestCase):
    def test_registry_describes_compressed_binary_storage(self):
        from src.cache.keys import (
            SCHOOL_METADATA,
            SCHOOL_RESULTS,
            RedisDataType,
            redis_key,
        )

        self.assertEqual(SCHOOL_RESULTS.data_type, RedisDataType.STRING)
        self.assertEqual(SCHOOL_METADATA.ttl, 86400)
        self.assertEqual(
            redis_key(SCHOOL_RESULTS, exam="acsee", year=2026, school="S0101"),
            "necta:v1:results:acsee:2026:S0101",
        )
        with self.assertRaises(KeyError):
            redis_key(SCHOOL_RESULTS, exam="acsee")

    def test_invalid_payload_is_not_written(self):
        cache = CacheService(client=MemoryRedis())
        with self.assertRaises(ValueError):
            cache.set(metadata_key("ftna", 2025), {"S0001": {"name": "Missing URL"}})
