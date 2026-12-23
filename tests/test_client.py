import time
import unittest
from unittest.mock import patch

import httpx

from src.crawler import client

URL = "https://onlinesys.necta.go.tz/results/2025/csee/index.htm"


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.requests = []
        client._paused_until.clear()
        self.addCleanup(client._paused_until.clear)

    def serve(self, *answers):
        """Answer requests in order; an exception is raised instead."""
        queue = list(answers)

        def handle(request):
            self.requests.append(request)
            answer = queue.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        fake = httpx.Client(transport=httpx.MockTransport(handle))
        self.addCleanup(fake.close)
        for target in (
            patch.object(client, "get_http_client", return_value=fake),
            patch.object(client, "RETRY_WAITS", (0, 0)),
        ):
            target.start()
            self.addCleanup(target.stop)

    def test_brief_failures_are_retried(self):
        self.serve(
            httpx.Response(502), httpx.ReadError("x"), httpx.Response(200, text="ok")
        )
        self.assertEqual(client.fetch_page(URL), "ok")
        self.assertEqual(len(self.requests), 3)

    def test_timeouts_and_missing_pages_are_not_retried(self):
        self.serve(httpx.ReadTimeout("slow"), httpx.Response(404))
        with self.assertRaises(httpx.ReadTimeout):
            client.fetch_page(URL)
        with self.assertRaises(httpx.HTTPStatusError):
            client.fetch_page(URL)
        self.assertEqual(len(self.requests), 2)

    def test_nothing_is_sent_while_necta_asks_for_a_pause(self):
        self.serve(httpx.Response(429, headers={"retry-after": "120"}))
        with self.assertRaises(httpx.HTTPStatusError):
            client.fetch_page(URL)
        with self.assertRaises(client.SitePaused):
            client.fetch_page(URL)
        self.assertEqual(len(self.requests), 1)

    def test_unchanged_page_is_not_downloaded_again(self):
        self.serve(httpx.Response(304))
        with self.assertRaises(client.PageUnchanged):
            client.fetch_page(URL, since=0.5)
        self.assertEqual(
            self.requests[0].headers["if-modified-since"],
            "Thu, 01 Jan 1970 00:00:00 GMT",
        )

    def test_requests_keep_a_steady_pace(self):
        self.serve(*(httpx.Response(200, text="ok") for _ in range(4)))
        started = time.monotonic()
        for _ in range(4):
            client.fetch_page(URL)
        self.assertGreaterEqual(
            time.monotonic() - started, 3 * client.MIN_GAP_SECONDS - 0.02
        )


if __name__ == "__main__":
    unittest.main()
