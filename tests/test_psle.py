import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import lookups
from src.crawler.client import PageUnchanged
from src.crawler.scraper import NectaScraper
from src.results_catalog import EXAMS, result_source
from src.schemas import (
    SchoolSearchResultsSchema,
    StudentResultQuerySchema,
)

FIXTURES = Path(__file__).parent / "fixtures"
BASE = "https://matokeo.necta.go.tz/results/2026/psle/"
PAGES = {
    BASE + "psle.htm": "psle_2026_index.htm",
    BASE + "results/reg_01.htm": "psle_2026_reg_01.htm",
    BASE + "results/distr_0101.htm": "psle_2026_distr_0101.htm",
    BASE + "results/shl_ps0101198.htm": "psle_2026_shl_ps0101198.htm",
}


def load(url, timeout=37):
    """Serve fixtures; other regions/districts are empty pages."""
    name = PAGES.get(url)
    return (FIXTURES / name).read_text(encoding="utf-8") if name else "<html></html>"


class PSLECatalogTests(unittest.TestCase):
    def test_release_sources_and_codes(self):
        self.assertEqual(EXAMS["psle"]["default_year"], 2026)
        self.assertEqual(result_source("psle", 2026), BASE + "psle.htm")
        self.assertTrue(result_source("psle", 2025).endswith("/2025/psle/psle.htm"))
        query = StudentResultQuerySchema(
            exam_type="psle", exam_year=2026, school_index_number="PS0101198"
        )
        self.assertEqual(query.school_index_number, "PS0101198")
        scraper = NectaScraper("psle")
        self.assertTrue(scraper.validate_school_number("ps0101198"))
        self.assertFalse(scraper.validate_school_number("PS010119"))
        self.assertFalse(
            SchoolSearchResultsSchema(index="PS0101198", name="X").is_private
        )
        self.assertTrue(SchoolSearchResultsSchema(index="P0101", name="X").is_private)


class PSLEMetadataTests(unittest.TestCase):
    def test_nested_index_is_crawled_once_and_searchable(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("src.crawler.scraper.cache_folder", Path(folder)),
        ):
            scraper = NectaScraper("psle")
            with patch.object(
                scraper, "_NectaScraper__load_page", side_effect=load
            ) as fetch:
                found = scraper.school_center_search(2026, "ACE PRIMARY", 3)
                calls = fetch.call_count
                scraper.school_center_search(2026, "BANGATA", 3)
                self.assertEqual(fetch.call_count, calls)
            # index + 26 regions + 7 Arusha districts
            self.assertEqual(calls, 1 + 26 + 7)
            ace = next(s for s in found if s["index"] == "PS0101198")
            self.assertEqual(ace["name"], "ACE PRIMARY SCHOOL")
            self.assertEqual(ace["region"], "ARUSHA")
            self.assertEqual(ace["district"], "ARUSHA")
            self.assertFalse(ace["is_private"])
            metadata = json.loads(
                (Path(folder) / "psle" / "2026" / "metadata.json").read_text()
            )
            self.assertEqual(
                metadata["PS0101198"]["url"], BASE + "results/shl_ps0101198.htm"
            )
            self.assertTrue(all(code.startswith("PS") for code in metadata))


class PSLECrawlTests(unittest.TestCase):
    def test_failed_crawl_resumes_without_reading_pages_again(self):
        broken = BASE + "results/distr_0101.htm"
        scraper = NectaScraper("psle")
        read = []

        def failing(url, since=None):
            if url == broken:
                raise ConnectionError("dropped")
            read.append(url)
            return load(url)

        create = scraper._NectaScraper__create_metadata
        with patch.object(scraper, "_NectaScraper__load_page", side_effect=failing):
            with self.assertRaises(ConnectionError):
                create(BASE + "psle.htm")
        with patch.object(
            scraper, "_NectaScraper__load_page", side_effect=load
        ) as fetch:
            self.assertIn("PS0101198", create(BASE + "psle.htm"))
            again = {call.args[0] for call in fetch.call_args_list} & set(read)
        self.assertEqual(again, set())

    def test_recheck_of_an_unchanged_index_costs_one_request(self):
        scraper = NectaScraper("psle")
        with patch.object(
            scraper, "_NectaScraper__load_page", side_effect=PageUnchanged()
        ) as fetch:
            with self.assertRaises(PageUnchanged):
                scraper._NectaScraper__create_metadata(BASE + "psle.htm", 1.0)
        self.assertEqual(fetch.call_count, 1)


class LookupTests(unittest.TestCase):
    def test_student_and_school_answers_name_the_school(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("src.crawler.scraper.cache_folder", Path(folder)),
            patch.object(NectaScraper, "_NectaScraper__load_page", staticmethod(load)),
        ):
            answer = lookups.student_result("psle", 2026, "ps0101198", "0008")
            self.assertEqual(
                answer.school, ("PS0101198", "ACE PRIMARY SCHOOL", "ARUSHA", "ARUSHA")
            )
            self.assertEqual(answer.student.average_grade, "B")
            summary = lookups.school_summary("psle", 2026, "PS0101198")
            self.assertIsNone(summary.results.results)  # Never the candidates.
            self.assertEqual(
                summary.results.performance.overall_performance.centre_gpa, 246.7
            )
            self.assertEqual(
                lookups.find_schools("psle", 2026, "ace primary arusha")[0].code,
                "PS0101198",
            )
            for what, school, number in (
                ("school", "PS9999999", "0001"),
                ("candidate", "PS0101198", "0999"),
            ):
                with self.assertRaises(lookups.NotFound) as caught:
                    lookups.student_result("psle", 2026, school, number)
                self.assertEqual(caught.exception.what, what)


class PSLESchoolResultsTests(unittest.TestCase):
    def test_school_page_is_parsed_and_cached(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("src.crawler.scraper.cache_folder", Path(folder)),
        ):
            scraper = NectaScraper("psle")
            with patch.object(
                scraper, "_NectaScraper__load_page", side_effect=load
            ) as fetch:
                ok, school = scraper.school_results(
                    school_index_number="ps0101198",
                    exam_year=2026,
                    format_results=True,
                )
                self.assertTrue(ok, school)
                ok, student = scraper.search_student_results(
                    school_index_number="PS0101198",
                    exam_year=2026,
                    student_index_number="0008",
                )
                self.assertEqual(
                    fetch.call_args_list[-1].args[0], BASE + "results/shl_ps0101198.htm"
                )
                self.assertEqual(
                    sum(
                        c.args[0].endswith("shl_ps0101198.htm")
                        for c in fetch.call_args_list
                    ),
                    1,
                )

        self.assertEqual(school.index_number, "PS0101198")
        self.assertFalse(school.is_private)
        total = {g.name: g.count for g in school.metrics.total}
        self.assertEqual(total, {"A": 7, "B": 3, "C": 0, "D": 0, "E": 0})
        self.assertEqual({g.name: g.count for g in school.metrics.female}["A"], 3)
        self.assertEqual(len(school.results), 10)
        first = school.results[0]
        self.assertEqual((first.index_number, first.sex), ("0001", "M"))
        self.assertEqual(first.average_grade, "A")
        self.assertIsNone(first.div)
        self.assertEqual(
            [(s.name, s.score) for s in first.results][:2],
            [("Kiswahili", "B"), ("English", "A")],
        )
        self.assertNotIn("Average Grade", [s.name for s in first.results])

        overall = school.performance.overall_performance
        self.assertEqual(overall.examination_centre_region, "ARUSHA")
        self.assertEqual(overall.centre_gpa, 246.7)
        self.assertEqual(overall.centre_gpa_remarks, "DARAJA A (BORA)")
        self.assertEqual(overall.total_passed_candidates, 10)
        self.assertIsNone(school.performance.division_performance)
        subjects = school.performance.subjects_performance
        self.assertEqual(len(subjects), 6)
        self.assertEqual(subjects[0].subject_name, "kiswahili")
        self.assertEqual(
            (subjects[0].reg, subjects[0].sat, subjects[0].passed, subjects[0].gpa),
            (10, 10, 10, 35.5),
        )
        self.assertEqual(subjects[1].compentency_level, "Daraja A (Bora)")

        self.assertTrue(ok)
        self.assertEqual((student.index_number, student.sex), ("0008", "F"))
        self.assertEqual(student.average_grade, "B")
        self.assertIn(("Science", "C"), [(s.name, s.score) for s in student.results])

    def test_unknown_school_is_reported(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("src.crawler.scraper.cache_folder", Path(folder)),
        ):
            scraper = NectaScraper("psle")
            with patch.object(scraper, "_NectaScraper__load_page", side_effect=load):
                ok, message = scraper.school_results(
                    school_index_number="PS9999999", exam_year=2026
                )
        self.assertFalse(ok)
        self.assertIn("not found", message)


if __name__ == "__main__":
    unittest.main()
