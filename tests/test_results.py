import json
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import sleep
from unittest.mock import patch

from src.crawler.result_cache import ResultCache
from src.results_catalog import EXAMS, result_source


class CatalogTests(unittest.TestCase):
    def test_current_releases_and_unpublished_year(self):
        self.assertEqual(EXAMS["acsee"]["default_year"], 2026)
        self.assertEqual(EXAMS["csee"]["default_year"], 2025)
        self.assertEqual(EXAMS["ftna"]["default_year"], 2025)
        self.assertIn("onlinesys", result_source("ftna", 2025))
        self.assertIn("onlinesys", result_source("acsee", 2026))
        with self.assertRaises(ValueError):
            result_source("csee", 2026)


class CacheTests(unittest.TestCase):
    def test_concurrent_misses_fetch_once_and_recover_corrupt_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "school.json"
            cache = ResultCache()
            calls = []

            def fetch():
                calls.append(1)
                sleep(0.01)
                return {"results": {"0001": {"div": "I"}}}

            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(
                    pool.map(lambda _: cache.get_or_fetch(path, fetch), range(8))
                )
            self.assertEqual(len(calls), 1)
            self.assertTrue(all(r == results[0] for r in results))
            self.assertEqual(json.loads(path.read_text()), results[0])
            path.write_text("{broken")
            self.assertEqual(cache.get_or_fetch(path, fetch), results[0])
            self.assertEqual(len(calls), 2)

    def test_failed_fetch_is_not_cached_and_not_repeated_at_once(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "school.json"
            cache = ResultCache()
            with self.assertRaises(TimeoutError):
                cache.get_or_fetch(path, lambda: (_ for _ in ()).throw(TimeoutError()))
            self.assertFalse(path.exists())
            with self.assertRaises(TimeoutError):
                cache.get_or_fetch(path, lambda: self.fail("asked again too soon"))
            cache._failures.clear()
            self.assertEqual(
                cache.get_or_fetch(path, lambda: {"ok": True}), {"ok": True}
            )

    def test_old_answer_is_served_then_rechecked_in_the_background(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "school.json"
            cache = ResultCache(refresh_after=3600)
            cache.get_or_fetch(path, lambda: {"v": 1})
            asked = []

            def recheck(since):
                asked.append(since)
                return {"v": 2}

            def get():
                value = cache.get_or_fetch(path, lambda: self.fail("saved"), recheck)
                cache._refresher and cache._refresher.shutdown(wait=True)
                cache._refresher = None
                return value

            self.assertEqual(get(), {"v": 1})
            self.assertEqual(asked, [])  # Fresh, so NECTA is left alone.
            cache._set_age(path, 7200)
            self.assertEqual(get(), {"v": 1})
            self.assertEqual(len(asked), 1)
            self.assertLess(asked[0], time.time() - 7200)
            self.assertEqual(get(), {"v": 2})

    def test_unchanged_or_failed_recheck_keeps_the_saved_answer(self):
        for name, recheck in {
            "unchanged": lambda since: None,
            "failed": lambda since: (_ for _ in ()).throw(TimeoutError()),
        }.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "school.json"
                cache = ResultCache(refresh_after=3600)
                cache.get_or_fetch(path, lambda: {"v": 1})
                cache._set_age(path, 7200)
                with patch("src.crawler.result_cache.logger"):
                    cache.get_or_fetch(path, lambda: self.fail("saved"), recheck)
                    cache._refresher.shutdown(wait=True)
                self.assertEqual(cache.read(path), {"v": 1})
                self.assertEqual(cache._age(path) < 60, name == "unchanged")

    def test_search_index_reused_until_file_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "metadata.json"
            path.write_text('{"S0001": {"name": "One"}}')
            cache = ResultCache()
            first = cache.index(path, lambda data: object())
            self.assertIs(first, cache.index(path, lambda data: object()))
            path.write_text('{"S0002": {"name": "Second school"}}')
            self.assertIsNot(first, cache.index(path, lambda data: object()))


if __name__ == "__main__":
    unittest.main()
