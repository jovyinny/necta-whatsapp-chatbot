import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.app import app, settings


class AppTests(unittest.TestCase):
    def test_app_starts_without_calling_necta(self):
        with (
            patch("src.app.warm_indexes") as warm,
            patch.object(settings, "REDIS_URL", None),
            patch("src.crawler.client.get_http_client") as necta,
            TestClient(app) as client,
        ):
            self.assertEqual(client.get("/health").json(), {"status": "ok"})
            self.assertEqual(client.get("/exams").json()["psle"]["default_year"], 2026)
        warm.assert_called_once_with()
        necta.assert_not_called()


if __name__ == "__main__":
    unittest.main()
