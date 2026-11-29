"""RFC 6238 TOTP (HMAC-SHA1, 6 digits, 30 s) using only the standard library.

SHA-1/6/30 is what every mainstream authenticator app supports; HMAC-SHA1 is
not affected by SHA-1 collision weaknesses.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

PERIOD = 30
DIGITS = 6
SECRET_BYTES = 20  # 160 bits, RFC 4226 recommended length
DRIFT_STEPS = 1  # accept the previous/next 30 s window (clock skew)


def generate_secret() -> str:
    return base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode("ascii").rstrip("=")


def _key(secret_b32: str) -> bytes:
    return base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8), casefold=True)


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // PERIOD)


def code_at(secret_b32: str, step: int) -> str:
    digest = hmac.new(_key(secret_b32), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**DIGITS).zfill(DIGITS)


def match_step(secret_b32: str, code: str, now: float | None = None) -> int | None:
    """Return the time step whose code equals `code`, or None.

    Every candidate is compared in constant time and none short-circuits, so
    timing does not reveal which window (if any) matched.
    """
    if len(code) != DIGITS or not code.isascii() or not code.isdigit():
        return None
    center = current_step(now)
    matched: int | None = None
    for step in range(center - DRIFT_STEPS, center + DRIFT_STEPS + 1):
        if hmac.compare_digest(code_at(secret_b32, step), code):
            matched = step
    return matched


def provisioning_uri(secret_b32: str, account: str, issuer: str) -> str:
    label = f"{quote(issuer, safe='')}:{quote(account, safe='')}"
    return (
        f"otpauth://totp/{label}?secret={secret_b32}&issuer={quote(issuer, safe='')}"
        f"&algorithm=SHA1&digits={DIGITS}&period={PERIOD}"
    )
