"""Authenticated encryption (Fernet: AES-128-CBC + HMAC-SHA256) for secrets at rest."""

import base64
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings


class DecryptionError(Exception):
    """Ciphertext is corrupt or was produced with another key."""


@lru_cache
def _fernet(explicit_key: str, secret_key: str) -> Fernet:
    if explicit_key:
        return Fernet(explicit_key.encode())
    # Dev fallback: domain-separated key derived from SECRET_KEY, so it never
    # equals the JWT signing key.
    raw = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None, info=b"supportflow-mfa-secret-v1"
    ).derive(secret_key.encode())
    return Fernet(base64.urlsafe_b64encode(raw))


def _current() -> Fernet:
    s = get_settings()
    return _fernet(s.mfa_encryption_key, s.secret_key)


def encrypt(plaintext: str) -> str:
    return _current().encrypt(plaintext.encode()).decode("ascii")


def decrypt(token: str) -> str:
    try:
        return _current().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise DecryptionError from exc
