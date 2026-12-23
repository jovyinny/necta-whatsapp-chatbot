"""What the bot can ask for. Every answer comes within seconds, or says it is still fetching."""

import re
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from threading import RLock
from typing import NamedTuple, TypeVar

import httpx

from src.crawler.scraper import NectaScraper
from src.logger import logger
from src.schemas import SchoolResultsSchema, StudentPerformanceSchema

# Sarufi gives up on a form step after 8 seconds.
ANSWER_WITHIN_SECONDS = 5
MAX_WAITING = 50

T = TypeVar("T")


class StillFetching(Exception):
    """NECTA has not answered yet. The work goes on, so asking again soon will do."""


class NectaUnavailable(Exception):
    """NECTA failed, or its page could not be read."""


class NotFound(Exception):
    """`what` is "school" or "candidate"."""

    def __init__(self, what: str):
        super().__init__(f"{what} not found")
        self.what = what


class CandidateNumber(NamedTuple):
    school: str
    candidate: str | None
    year: int | None


class School(NamedTuple):
    code: str
    name: str
    region: str | None = None
    district: str | None = None


class StudentAnswer(NamedTuple):
    school: School
    student: StudentPerformanceSchema


class SchoolAnswer(NamedTuple):
    school: School
    results: SchoolResultsSchema


_pool = ThreadPoolExecutor(4, thread_name_prefix="lookup")
_waiting: dict[tuple, Future] = {}
_waiting_lock = RLock()


def within(key: tuple, work: Callable[[], T], seconds: float | None = None) -> T:
    """The answer if it is ready in time. People asking for the same thing share one fetch."""
    with _waiting_lock:
        future = _waiting.get(key)
        if future is None:
            if len(_waiting) >= MAX_WAITING:
                raise StillFetching
            future = _waiting[key] = _pool.submit(work)
            future.add_done_callback(lambda _: _forget(key))
    try:
        return future.result(ANSWER_WITHIN_SECONDS if seconds is None else seconds)
    except NotFound:
        raise
    except (httpx.HTTPError, ValueError, TimeoutError) as error:
        if not future.done():
            raise StillFetching from None
        logger.warning("Lookup failed: %s", type(error).__name__)
        raise NectaUnavailable from error


def _forget(key: tuple):
    with _waiting_lock:
        _waiting.pop(key, None)


NUMBER = re.compile(
    r"(PS\s*\d{7}|[SP]\s*\d{4})(?:\s*[/.\-\s]\s*(\d{1,4}))?(?:\s*[/.\-]\s*(20\d{2}))?",
    re.I,
)


def parse_number(text: str) -> CandidateNumber | None:
    """Read S0101, S0101/0023, S0101.0023.2025 or PS0101198-0001 as people type them."""
    match = NUMBER.fullmatch(text.strip())
    if not match:
        return None
    school, candidate, year = match.groups()
    return CandidateNumber(
        re.sub(r"\s", "", school).upper(),
        candidate.zfill(4) if candidate else None,
        int(year) if year else None,
    )


def find_schools(exam: str, year: int, text: str, limit: int = 10) -> list[School]:
    found = within(
        ("find", exam, year, text.strip().upper(), limit),
        lambda: NectaScraper(exam).school_center_search(year, text, limit),
    )
    return [
        School(s["index"], s["name"], s.get("region"), s.get("district")) for s in found
    ]


def student_result(exam: str, year: int, school: str, candidate: str) -> StudentAnswer:
    def work():
        scraper = NectaScraper(exam)
        ok, _ = scraper.school_results(school_index_number=school, exam_year=year)
        if not ok:
            raise NotFound("school")
        ok, student = scraper.search_student_results(
            school_index_number=school,
            exam_year=year,
            student_index_number=candidate,
        )
        if not ok:
            raise NotFound("candidate")
        return StudentAnswer(_school(scraper, year, school), student)

    return within(("student", exam, year, school.upper(), candidate), work)


def school_summary(
    exam: str, year: int, school: str, seconds: float | None = None
) -> SchoolAnswer:
    """How a school did, without its candidates."""

    def work():
        scraper = NectaScraper(exam)
        ok, results = scraper.school_results(
            school_index_number=school,
            exam_year=year,
            format_results=True,
            include_student_results=False,
        )
        if not ok:
            raise NotFound("school")
        return SchoolAnswer(_school(scraper, year, school), results)

    return within(("school", exam, year, school.upper()), work, seconds)


def _school(scraper: NectaScraper, year: int, code: str) -> School:
    code = code.strip().upper()
    found = scraper.school_center_search(year, code, 1)
    match = found[0] if found else {"index": code, "name": code}
    return School(
        match["index"], match["name"], match.get("region"), match.get("district")
    )
