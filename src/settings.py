"""Settings, all from environment variables."""

import re

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", env_ignore_empty=True
    )

    DATA_DIR: str = "data"
    REDIS_URL: str | None = None
    CACHE_TTL_SECONDS: int = Field(default=86400, ge=1)
    # Saved results older than this are checked with NECTA again, in the background.
    RESULTS_REFRESH_SECONDS: int = Field(default=604800, ge=3600)
    # Load missing school indexes when the app starts, so no visitor waits for them.
    WARM_INDEXES: bool = False
    CRAWLER_USER_AGENT: str = "necta-whatsapp-chatbot/1.0 (results lookup)"


settings = Settings()

# PSLE (STD 7) schools use PS + 7 digits, e.g. PS0101198.
SCHOOL_INDEX_NUMBER_PATTERN = re.compile(r"(PS\d{7}|(P|S)\d{4})")
PRIVATE_CENTRE_PATTERN = re.compile(r"P\d{4}")
STUDENT_INDEX_NUMBER_PATTERN = re.compile(r"(\d{4})")
INTEGER_PATTERN = re.compile(r"^\d+$")


def is_private_centre(index_number: str) -> bool:
    """Private candidate centres are P + 4 digits; PSLE PS codes are schools."""
    return bool(PRIVATE_CENTRE_PATTERN.fullmatch(index_number.strip().upper()))
