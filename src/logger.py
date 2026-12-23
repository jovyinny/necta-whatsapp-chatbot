"""One logger for the app."""

import logging

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
# httpx logs every address it opens, which would name the schools people look up.
logging.getLogger("httpx").setLevel(logging.WARNING)

logger = logging.getLogger("necta")
