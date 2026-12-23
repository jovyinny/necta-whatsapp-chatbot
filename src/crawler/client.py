"""The only way out to NECTA: few connections, a steady pace, and a pause when asked."""

import time
from email.utils import formatdate, parsedate_to_datetime
from threading import BoundedSemaphore, Lock
from urllib.parse import urlparse

import httpx

from src.logger import logger

USER_AGENT = "necta-whatsapp-chatbot/1.0 (results lookup)"
MAX_PARALLEL = 2
MIN_GAP_SECONDS = 0.2
RETRY_WAITS = (1, 3)
DEFAULT_PAUSE_SECONDS = 60
MAX_PAUSE_SECONDS = 900

_client = None
_client_lock = Lock()
_slots = BoundedSemaphore(MAX_PARALLEL)
_pace_lock = Lock()
_next_start = 0.0
_paused_until = {}  # host -> monotonic time


class PageUnchanged(Exception):
    """NECTA says the page has not changed since we last read it."""


class SitePaused(httpx.HTTPError):
    """NECTA asked us to slow down, so nothing is sent until the pause ends."""


def get_http_client():
    global _client
    with _client_lock:
        if _client is None or _client.is_closed:
            _client = httpx.Client(
                # onlinesys often takes 20s or more to start a secure session, then
                # answers in milliseconds, so connections are few and reused.
                timeout=httpx.Timeout(37, connect=75),
                follow_redirects=True,
                headers={"User-Agent": USER_AGENT},
                limits=httpx.Limits(
                    max_connections=MAX_PARALLEL,
                    max_keepalive_connections=MAX_PARALLEL,
                    keepalive_expiry=300,
                ),
            )
        return _client


def close_http_client():
    global _client
    with _client_lock:
        if _client is not None:
            _client.close()
            _client = None


def _wait_turn():
    global _next_start
    with _pace_lock:
        now = time.monotonic()
        start = max(now, _next_start)
        _next_start = start + MIN_GAP_SECONDS
    time.sleep(start - now)


def _pause_seconds(value: str | None) -> float:
    """Retry-After is either seconds or a date."""
    if not value:
        return DEFAULT_PAUSE_SECONDS
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(value).timestamp() - time.time()
        except ValueError:
            return DEFAULT_PAUSE_SECONDS
    return min(max(seconds, 1), MAX_PAUSE_SECONDS)


def _get(url: str, headers: dict) -> httpx.Response:
    host = urlparse(url).hostname
    with _slots:
        if time.monotonic() < _paused_until.get(host, 0):
            raise SitePaused(f"{host} asked for a pause")
        _wait_turn()
        response = get_http_client().get(url, headers=headers)
    if response.status_code in (429, 503):
        seconds = _pause_seconds(response.headers.get("retry-after"))
        _paused_until[host] = time.monotonic() + seconds
        logger.warning("NECTA answered %s, pausing %ss", response.status_code, seconds)
    return response


def fetch_page(url: str, since: float | None = None) -> str:
    """Read a page. With `since`, raise PageUnchanged if it is no newer than that time."""
    headers = {"If-Modified-Since": formatdate(since, usegmt=True)} if since else {}
    for wait in (*RETRY_WAITS, None):
        try:
            response = _get(url, headers)
        except (httpx.NetworkError, httpx.RemoteProtocolError):
            if wait is None:
                raise
        else:
            if response.status_code == 304:
                raise PageUnchanged(url)
            # 503 already set a pause, and a timeout means the site is struggling:
            # neither is retried.
            if response.status_code not in (500, 502, 504) or wait is None:
                response.raise_for_status()
                return response.text
        time.sleep(wait)
    raise AssertionError("unreachable")
