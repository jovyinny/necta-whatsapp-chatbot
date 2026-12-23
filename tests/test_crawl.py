import unittest
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
