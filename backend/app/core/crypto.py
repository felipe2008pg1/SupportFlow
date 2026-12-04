"""Authenticated encryption (Fernet: AES-128-CBC + HMAC-SHA256) for secrets at rest.

Keys can be rotated: the first key encrypts, every configured key can decrypt
(`MultiFernet`). See `python -m app.cli rotate-mfa-keys`.
"""

import base64
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings


class DecryptionError(Exception):
    """Ciphertext is corrupt or was produced with another key."""


@lru_cache
def _fernet(explicit_key: str, previous_keys: tuple[str, ...], secret_key: str) -> MultiFernet:
    if explicit_key:
        primary = Fernet(explicit_key.encode())
    else:
        # Dev fallback: domain-separated key derived from SECRET_KEY, so it never
        # equals the JWT signing key.
        raw = HKDF(
            algorithm=hashes.SHA256(), length=32, salt=None, info=b"supportflow-mfa-secret-v1"
        ).derive(secret_key.encode())
        primary = Fernet(base64.urlsafe_b64encode(raw))
    return MultiFernet([primary, *(Fernet(k.encode()) for k in previous_keys)])


def _current() -> MultiFernet:
    s = get_settings()
    return _fernet(s.mfa_encryption_key, s.mfa_previous_keys, s.secret_key)


def encrypt(plaintext: str) -> str:
    return _current().encrypt(plaintext.encode()).decode("ascii")


def decrypt(token: str) -> str:
    try:
        return _current().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise DecryptionError from exc


def rotate(token: str) -> str:
    """Re-encrypt `token` with the primary key (it may have been made with a previous one)."""
    try:
        return _current().rotate(token.encode()).decode("ascii")
    except (InvalidToken, ValueError) as exc:
        raise DecryptionError from exc