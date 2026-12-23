"""The bot's own server."""

from contextlib import asynccontextmanager
from threading import Thread

from fastapi import FastAPI

from src.bot.routes import router
from src.cache.service import CacheService
from src.crawl import warm_indexes
from src.crawler.client import close_http_client
from src.crawler.result_cache import result_cache
from src.results_catalog import EXAMS
from src.settings import settings


@asynccontextmanager
async def lifespan(app):
    result_cache.service = CacheService.from_url(settings.REDIS_URL)
    result_cache.ttl = settings.CACHE_TTL_SECONDS
    result_cache.refresh_after = settings.RESULTS_REFRESH_SECONDS
    # Only lists not saved yet are read, so no visitor waits for them.
    Thread(target=warm_indexes, name="warm-indexes", daemon=True).start()
    try:
        yield
    finally:
        result_cache.stop_refreshing()
        close_http_client()
        result_cache.service.close()


app = FastAPI(title="NECTA chatbot", lifespan=lifespan)
app.include_router(router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/exams")
def exams() -> dict:
    """The exams and years the bot can answer for."""
    return EXAMS
