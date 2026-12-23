"""Gzip-compressed UTF-8 JSON payloads."""

import gzip
import json


def compress_json(value: dict) -> bytes:
    return gzip.compress(
        json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8"),
        compresslevel=6,
        mtime=0,
    )


def decompress_json(value: bytes) -> dict:
    decoded = json.loads(gzip.decompress(value).decode("utf-8"))
    if not isinstance(decoded, dict):
        raise ValueError("Cached payload must be a JSON object")
    return decoded
