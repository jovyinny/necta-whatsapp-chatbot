"""POST /bot: Sarufi sends each message here and shows what comes back."""

import hashlib
import hmac
import json
import re
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from src.bot.steps import read_chat, reply
from src.settings import settings

SIGNATURE_AGE_SECONDS = 300
MIN_SECRET_LENGTH = 32
MAX_BODY_BYTES = 64 * 1024

router = APIRouter()


def signed_by_sarufi(secret: str, header: str, body: bytes, now: float) -> bool:
    """Check X-Sarufi-Signature: t=<unix seconds>,v1=<hex> over "t.body"."""
    parts = [part.strip().partition("=") for part in header.split(",")]
    stamp = next((value for name, _, value in parts if name == "t"), "")
    if not re.fullmatch(r"[0-9]{1,12}", stamp):
        return False
    if abs(now - int(stamp)) > SIGNATURE_AGE_SECONDS:
        return False
    expected = hmac.new(
        secret.encode(), stamp.encode() + b"." + body, hashlib.sha256
    ).hexdigest()
    return any(
        name == "v1" and hmac.compare_digest(value.encode(), expected.encode())
        for name, _, value in parts
    )


@router.post("/bot")
async def bot(request: Request) -> dict:
    secret = settings.SARUFI_SIGNING_SECRET
    if not secret or len(secret) < MIN_SECRET_LENGTH:
        raise HTTPException(503, "SARUFI_SIGNING_SECRET is not set")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(413)
    header = request.headers.get("x-sarufi-signature", "")
    if not signed_by_sarufi(secret, header, bytes(body), time.time()):
        raise HTTPException(401)
    try:
        data = json.loads(body)
        message, variables = data["message"], data.get("variables") or {}
        text, button_id = str(message.get("text") or ""), message.get("button_id")
        chat = read_chat(variables.get("chat"))
    except (ValueError, KeyError, AttributeError, TypeError) as error:
        raise HTTPException(400) from error
    # Lookups wait on NECTA, so they run outside the event loop.
    messages = await run_in_threadpool(
        reply, text, str(button_id) if button_id else None, chat
    )
    return {"messages": messages, "chat": chat.model_dump()}
