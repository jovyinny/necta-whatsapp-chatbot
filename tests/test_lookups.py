import time
import unittest
from threading import Event
from unittest.mock import patch

import httpx

from src import lookups
from src.lookups import NectaUnavailable, NotFound, StillFetching


class NumberTests(unittest.TestCase):
    def test_numbers_are_read_as_people_type_them(self):
        for text, expected in {
            "S0101": ("S0101", None, None),
            " s0101/0023 ": ("S0101", "0023", None),
            "s 0101 23": ("S0101", "0023", None),
            "P0101.0023.2025": ("P0101", "0023", 2025),
            "ps0101198-0001": ("PS0101198", "0001", None),
        }.items():
            with self.subTest(text):
                self.assertEqual(lookups.parse_number(text), expected)

    def test_names_and_wrong_numbers_are_not_numbers(self):
        for text in ("Azania", "S010", "PS0101/0001", "S0101/00234", ""):
            with self.subTest(text):
                self.assertIsNone(lookups.parse_number(text))


class WithinTests(unittest.TestCase):
    def test_slow_work_says_still_fetching_then_answers_once_for_everyone(self):
        release, calls = Event(), []

        def work():
            calls.append(1)
            release.wait(5)
            return "ready"

        for _ in range(3):
            with self.assertRaises(StillFetching):
                lookups.within(("slow",), work, 0.01)
        release.set()
        self.assertEqual(lookups.within(("slow",), work, 5), "ready")
        self.assertEqual(len(calls), 1)

    def test_failures_are_told_apart_and_do_not_stick(self):
        def failing(error):
            def work():
                raise error

            return work

        with patch.object(lookups, "logger"):
            for error in (httpx.ConnectTimeout("x"), ValueError("x"), TimeoutError()):
                with self.subTest(error), self.assertRaises(NectaUnavailable):
                    lookups.within(("bad",), failing(error), 5)
        with self.assertRaises(NotFound):
            lookups.within(("bad",), failing(NotFound("school")), 5)
        time.sleep(0.05)
        self.assertEqual(lookups.within(("bad",), lambda: "ok", 5), "ok")

    def test_a_crowd_does_not_pile_up_work(self):
        with patch.object(lookups, "MAX_WAITING", 0), self.assertRaises(StillFetching):
            lookups.within(("extra",), lambda: self.fail("should not start"), 5)


if __name__ == "__main__":
    unittest.main()
