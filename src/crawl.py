"""Load school indexes ahead of visitors: python -m src.crawl"""

import sys
import time

from src.cache.service import CacheService
from src.crawler.client import close_http_client
from src.crawler.result_cache import result_cache
from src.crawler.scraper import NectaScraper
from src.logger import logger
from src.results_catalog import EXAMS
from src.settings import settings

ROUNDS = 3
ROUND_WAIT_SECONDS = 90


def warm_indexes() -> int:
    """Read every index not saved yet, one at a time, newest first. Returns failures.

    NECTA often drops a first connection, so what failed is tried again later.

    School result pages are never crawled in bulk; they are read when asked for.
    """
    releases = sorted(
        ((year, exam) for exam, release in EXAMS.items() for year in release["years"]),
        reverse=True,
    )
    for round_number in range(ROUNDS):
        if round_number:
            time.sleep(ROUND_WAIT_SECONDS)
        failed = []
        for year, exam in releases:
            try:
                schools = NectaScraper(exam)._metadata(year)
                logger.info("%s %s index ready: %s schools", exam, year, len(schools))
            except Exception as error:
                failed.append((year, exam))
                logger.warning("%s %s index not loaded: %s", exam, year, error)
        releases = failed
        if not failed:
            break
    return len(failed)


if __name__ == "__main__":
    result_cache.service = CacheService.from_url(settings.REDIS_URL)
    result_cache.ttl = settings.CACHE_TTL_SECONDS
    try:
        sys.exit(1 if warm_indexes() else 0)
    finally:
        close_http_client()
        result_cache.service.close()
