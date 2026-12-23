import unittest
from unittest.mock import patch

import httpx

from src import crawl


class WarmIndexTests(unittest.TestCase):
    def test_only_failed_indexes_are_tried_again(self):
        asked = []

        def metadata(scraper, year):
            asked.append((scraper.exam_type.value, year))
            if asked.count(("acsee", 2026)) == 1 and asked[-1] == ("acsee", 2026):
                raise TimeoutError("handshake")
            return {"S0101": {}}

        with (
            patch.object(crawl.NectaScraper, "_metadata", metadata),
            patch.object(crawl.time, "sleep") as wait,
            patch.object(crawl, "logger"),
        ):
            self.assertEqual(crawl.warm_indexes(), 0)
        self.assertEqual(asked.count(("acsee", 2026)), 2)
        self.assertEqual(asked.count(("csee", 2025)), 1)
        wait.assert_called_once()


class NewReleaseTests(unittest.TestCase):
    def test_a_published_next_year_is_reported_and_missing_ones_are_not(self):
        published = "https://onlinesys.necta.go.tz/results/2026/csee/index.htm"

        def fetch(url):
            if url != published:
                raise httpx.HTTPError("404")

        with patch.object(crawl, "fetch_page", fetch), patch.object(crawl, "logger"):
            self.assertEqual(crawl.find_new_releases(), [published])


if __name__ == "__main__":
    unittest.main()
