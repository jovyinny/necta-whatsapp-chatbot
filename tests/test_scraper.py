import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from pydantic import ValidationError

from src.crawler.scraper import NectaScraper
from src.schemas import SchoolSearchQuerySchema

INDEX = '<div><a href="results/P0101.htm">P0101 AZANIA CENTRE</a><a href="results/s0101.htm">S0101 AZANIA SCHOOL</a></div>'
PAGE = """<table><tr><td>Unrelated heading</td></tr></table>
<table><tr><th>SEX</th><th>I</th><th>II</th><th>III</th><th>IV</th><th>0</th></tr>
<tr><td>F</td><td>1</td><td>0</td><td>0</td><td>0</td><td>0</td></tr>
<tr><td>M</td><td>0</td><td>1</td><td>0</td><td>0</td><td>0</td></tr>
<tr><td>T</td><td>1</td><td>1</td><td>0</td><td>0</td><td>0</td></tr></table>
<table><tr><th>CNO</th><th>SEX</th><th>AGGT</th><th>DIV</th><th>DETAILED SUBJECTS</th></tr>
<tr><td>P0101/0001</td><td>F</td><td>9</td><td>I</td><td>LIT ENG - 'A' B/MATH - 'B'</td></tr>
<tr><td>P0101/0002</td><td>M</td><td>-</td><td>ABS</td><td>PHYSICS - 'X'</td></tr></table>"""


class ScraperTests(unittest.TestCase):
    def test_all_latest_releases_and_legacy_paragraph_cells(self):
        for exam, year in [
            ("acsee", 2026),
            ("csee", 2025),
            ("ftna", 2025),
            ("acsee", 2023),
        ]:
            with (
                self.subTest(exam=exam, year=year),
                tempfile.TemporaryDirectory() as folder,
            ):
                scraper = NectaScraper(exam)

                def load(url, timeout=37):
                    return INDEX if url.endswith(("index.htm", "ftna.htm")) else PAGE

                with (
                    patch("src.crawler.scraper.cache_folder", Path(folder)),
                    patch.object(
                        scraper, "_NectaScraper__load_page", side_effect=load
                    ) as request,
                ):
                    ok, school = scraper.school_results(
                        school_index_number="P0101", exam_year=year, format_results=True
                    )
                    self.assertTrue(ok)
                    self.assertEqual(school.metrics.total[0].count, 1)
                    self.assertEqual(school.results[0].results[0].name, "LIT ENG")
                    self.assertEqual(school.results[1].aggt, None)
                    self.assertTrue(school.is_private)
                    self.assertIn(
                        "results/P0101.htm", request.call_args_list[-1].args[0]
                    )
                    scraper.school_results(school_index_number="P0101", exam_year=year)
                    self.assertEqual(request.call_count, 2)

    def test_invalid_year_and_index(self):
        scraper = NectaScraper("csee")
        self.assertFalse(scraper.validate_exam_year(2026))
        self.assertFalse(scraper.validate_exam_year(2000))
        self.assertFalse(scraper.validate_school_number("S0101junk"))

    def test_only_published_years_are_accepted(self):
        self.assertEqual(
            SchoolSearchQuerySchema(
                exam_type="csee", exam_year=2025, school_name="Azania"
            ).exam_year,
            2025,
        )
        with self.assertRaises(ValidationError):
            SchoolSearchQuerySchema(
                exam_type="csee", exam_year=2026, school_name="Azania"
            )

    def test_upstream_timeout_is_not_reported_as_missing_results(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("src.crawler.scraper.cache_folder", Path(folder)),
        ):
            scraper = NectaScraper("acsee")
            with patch.object(
                scraper,
                "_NectaScraper__load_page",
                side_effect=httpx.ReadTimeout("timeout"),
            ):
                with self.assertRaises(httpx.ReadTimeout):
                    scraper.school_results(school_index_number="S0101", exam_year=2026)


class HistoricalFTNATests(unittest.TestCase):
    def test_prem_number_and_malformed_rows_use_header_positions(self):
        from bs4 import BeautifulSoup

        table = BeautifulSoup(
            """<table><tr><td>CNO</td><td>PREM NO</td><td>SEX</td><td>AGGT</td><td>DIV</td><td>DETAILED SUBJECTS</td></tr><td><p>P0321/0001</p></td><td></td><td><p>F</p></td><td>34</td><td>REFERRED</td><td>CIV-'F' B/MATH-'D'</td></table>""",
            "html.parser",
        ).table
        results = NectaScraper("ftna")._NectaScraper__student_results_extractor(table)
        self.assertEqual(results["0001"]["sex"], "F")
        self.assertEqual(results["0001"]["aggt"], "34")
        self.assertEqual(results["0001"]["div"], "REFERRED")
        self.assertEqual(results["0001"]["results"]["B/MATH"], "D")
        absent = BeautifulSoup(
            str(table).replace("CIV-'F' B/MATH-'D'", "ABS"), "html.parser"
        ).table
        status = NectaScraper("ftna")._NectaScraper__student_results_extractor(absent)
        self.assertEqual(status["0001"]["results"], {"status": "ABS"})


class CacheDirectoryTests(unittest.TestCase):
    def test_first_requests_can_create_the_same_exam_directory(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "acsee"
            barrier = Barrier(4)
            original = Path.mkdir

            def synchronized_mkdir(path, *args, **kwargs):
                if path == target:
                    barrier.wait(timeout=3)
                return original(path, *args, **kwargs)

            with (
                patch("src.crawler.scraper.cache_folder", Path(folder)),
                patch.object(Path, "mkdir", synchronized_mkdir),
            ):
                with ThreadPoolExecutor(max_workers=4) as pool:
                    paths = list(
                        pool.map(lambda _: NectaScraper("acsee").cache_dir, range(4))
                    )
            self.assertEqual(paths, [target] * 4)


class PublishedIndexTests(unittest.TestCase):
    def test_real_acsee_backslash_links_search_and_cached_urls(self):
        html = (Path(__file__).parent / "fixtures" / "acsee_2026_index.htm").read_text()
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("src.crawler.scraper.cache_folder", Path(folder)),
        ):
            scraper = NectaScraper("acsee")
            with patch.object(
                scraper, "_NectaScraper__load_page", return_value=html
            ) as fetch:
                found = scraper.school_center_search(2026, "azania", 10)
                self.assertEqual({s["index"] for s in found}, {"S0101", "P0101"})
                scraper.school_center_search(2026, "za", 10)
                self.assertEqual(fetch.call_count, 1)
            import json

            metadata = json.loads(
                (Path(folder) / "acsee" / "2026" / "metadata.json").read_text()
            )
            self.assertEqual(
                metadata["S0101"]["url"],
                "https://onlinesys.necta.go.tz/results/2026/acsee/results/s0101.htm",
            )
            self.assertEqual(
                metadata["P0101"]["url"],
                "https://onlinesys.necta.go.tz/results/2026/acsee/results/p0101.htm",
            )
