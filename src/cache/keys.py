"""Cache names, expiry defaults, and stored data contracts."""

import re
from dataclasses import dataclass
from enum import Enum
from typing import NamedTuple, TypedDict


class SchoolMetadata(TypedDict):
    name: str
    url: str


class StudentResult(TypedDict):
    sex: str
    aggt: str
    div: str
    results: dict[str, str]


class SchoolResult(TypedDict):
    index_number: str
    is_private: bool
    metrics: dict[str, dict[str, int]]
    results: dict[str, StudentResult]
    performance: dict


Metadata = dict[str, SchoolMetadata]


class RedisDataType(Enum):
    """Redis storage types for documentation and discoverability."""

    STRING = "string"
    JSON = "json"
    HASH = "hash"
    SET = "set"
    ZSET = "zset"
    LIST = "list"


class KeyConfig(NamedTuple):
    pattern: str
    data_type: RedisDataType
    ttl: int | None
    description: str


# NECTA namespace. v1 versions the gzip JSON payload contract.
SCHOOL_METADATA = KeyConfig(
    pattern="necta:v1:metadata:{exam}:{year}",
    data_type=RedisDataType.STRING,
    ttl=86400,
    description="Gzip JSON school index: {centre: {name, url}}. See Metadata.",
)
SCHOOL_RESULTS = KeyConfig(
    pattern="necta:v1:results:{exam}:{year}:{school}",
    data_type=RedisDataType.STRING,
    ttl=86400,
    description="Gzip JSON parsed school results. See SchoolResult; excludes formatted API variants.",
)


def redis_key(config: KeyConfig, **kwargs) -> str:
    """Format a registered pattern; missing parameters raise KeyError."""
    return config.pattern.format(**kwargs)


@dataclass(frozen=True)
class CacheEntry:
    name: str
    ttl: int
    kind: str

    def validate(self, value: dict) -> bool:
        if not isinstance(value, dict) or not value:
            return False
        if self.kind == "metadata":
            return all(
                isinstance(item, dict)
                and isinstance(item.get("name"), str)
                and isinstance(item.get("url"), str)
                for item in value.values()
            )
        return (
            isinstance(value.get("index_number"), str)
            and isinstance(value.get("is_private"), bool)
            and isinstance(value.get("metrics"), dict)
            and isinstance(value.get("results"), dict)
            and isinstance(value.get("performance"), dict)
        )


def cache_key(kind: str, exam: str, year: int, school: str | None = None) -> str:
    if kind not in {"metadata", "results"} or exam not in {
        "acsee",
        "csee",
        "ftna",
        "psle",
    }:
        raise ValueError("Invalid cache resource or exam")
    if kind == "results" and (
        not school or not re.fullmatch(r"[SP]\d{4}|PS\d{7}", school.upper())
    ):
        raise ValueError("Results keys require a school index")
    if kind == "metadata" and school is not None:
        raise ValueError("Metadata keys do not include a school")
    return redis_key(
        SCHOOL_METADATA if kind == "metadata" else SCHOOL_RESULTS,
        exam=exam,
        year=year,
        school=school.upper() if school else None,
    )


def metadata_key(exam: str, year: int, ttl: int = SCHOOL_METADATA.ttl) -> CacheEntry:
    return CacheEntry(cache_key("metadata", exam, year), ttl, "metadata")


def results_key(
    exam: str, year: int, school: str, ttl: int = SCHOOL_RESULTS.ttl
) -> CacheEntry:
    return CacheEntry(cache_key("results", exam, year, school), ttl, "results")
