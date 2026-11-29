import pytest
from pydantic import ValidationError

from app.core import crypto, totp
from app.core.config import Settings

# RFC 6238 Appendix B secret ("12345678901234567890"), truncated to 6 digits.
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"


@pytest.mark.parametrize(
    "timestamp,expected",
    [(59, "287082"), (1111111109, "081804"), (1111111111, "050471"), (1234567890, "005924"), (2000000000, "279037")],
)
def test_rfc6238_vectors(timestamp, expected):
    assert totp.code_at(RFC_SECRET, timestamp // totp.PERIOD) == expected


def test_match_step_accepts_adjacent_windows_only():
    now = 1_700_000_000
    step = totp.current_step(now)
    for offset in (-1, 0, 1):
        assert totp.match_step(RFC_SECRET, totp.code_at(RFC_SECRET, step + offset), now) == step + offset
    assert totp.match_step(RFC_SECRET, totp.code_at(RFC_SECRET, step + 2), now) is None
    assert totp.match_step(RFC_SECRET, totp.code_at(RFC_SECRET, step - 2), now) is None


@pytest.mark.parametrize("bad", ["", "12345", "1234567", "12345a", "١٢٣٤٥٦", " 123456", "123 456"])
def test_match_step_rejects_malformed_codes(bad):
    assert totp.match_step(RFC_SECRET, bad, 1_700_000_000) is None


def test_generated_secret_is_160_bits_base32():
    s = totp.generate_secret()
    assert len(s) == 32 and totp.generate_secret() != s
    assert len(totp._key(s)) == 20


def test_provisioning_uri_escapes_label():
    uri = totp.provisioning_uri(RFC_SECRET, "a+b@example.com", "Support Flow")
    assert uri.startswith("otpauth://totp/Support%20Flow:a%2Bb%40example.com?secret=")
    assert "issuer=Support%20Flow" in uri and "digits=6" in uri and "period=30" in uri


def test_encrypt_roundtrip_and_tamper_detection():
    token = crypto.encrypt("secret-value")
    assert "secret-value" not in token and crypto.decrypt(token) == "secret-value"
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt(token[:-4] + "AAAA")
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt("not-a-token")


def test_production_requires_valid_mfa_key(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.delenv("MFA_ENCRYPTION_KEY", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", "not-a-fernet-key")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
