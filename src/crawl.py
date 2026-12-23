"""Load school indexes ahead of visitors: python -m src.crawl"""

import sys

from src.cache.service import CacheService
from src.crawler.client import close_http_client
from src.crawler.result_cache import result_cache
from src.crawler.scraper import NectaScraper
from src.logger import logger
from src.results_catalog import EXAMS
from src.settings import settings


def warm_indexes() -> int:
    """Read every index not saved yet, one at a time, newest first. Returns failures.

    School result pages are never crawled in bulk; they are read when asked for.
    """
    releases = sorted(
        ((year, exam) for exam, release in EXAMS.items() for year in release["years"]),
        reverse=True,
    )
    failed = 0
    for year, exam in releases:
        try:
            schools = NectaScraper(exam)._metadata(year)
            logger.info("%s %s index ready: %s schools", exam, year, len(schools))
        except Exception as error:
            failed += 1
            logger.warning("%s %s index not loaded: %s", exam, year, error)
    return failed


if __name__ == "__main__":
    result_cache.service = CacheService.from_url(settings.REDIS_URL)
    result_cache.ttl = settings.CACHE_TTL_SECONDS
    try:
        sys.exit(1 if warm_indexes() else 0)
    finally:
        close_http_client()
        result_cache.service.close()
