import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app import cli
from app.core import crypto
from app.core.config import Settings, get_settings
from app.models.user import Role, User
from tests.test_auth import make_user

OLD = Fernet.generate_key().decode()
NEW = Fernet.generate_key().decode()


def use_keys(monkeypatch, primary, previous=()):
    settings = get_settings()
    monkeypatch.setattr(settings, "mfa_encryption_key", primary)
    monkeypatch.setattr(settings, "mfa_encryption_keys_previous", ",".join(previous))


def test_previous_key_still_decrypts_during_rotation(monkeypatch):
    use_keys(monkeypatch, OLD)
    token = crypto.encrypt("totp-secret")

    use_keys(monkeypatch, NEW, [OLD])
    assert crypto.decrypt(token) == "totp-secret"
    # New writes use the primary key only.
    fresh = crypto.encrypt("other")
    use_keys(monkeypatch, NEW)
    assert crypto.decrypt(fresh) == "other"
    # Once the previous key is dropped, tokens made with it are unreadable.
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt(token)


def test_rotate_reencrypts_with_primary_key(monkeypatch):
    use_keys(monkeypatch, OLD)
    token = crypto.encrypt("totp-secret")
    use_keys(monkeypatch, NEW, [OLD])
    rotated = crypto.rotate(token)
    use_keys(monkeypatch, NEW)
    assert crypto.decrypt(rotated) == "totp-secret"
    with pytest.raises(crypto.DecryptionError):
        crypto.rotate("not-a-token")


def test_settings_validate_previous_keys(monkeypatch):
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", NEW)
    monkeypatch.setenv("MFA_ENCRYPTION_KEYS_PREVIOUS", f"{OLD}, {Fernet.generate_key().decode()}")
    assert len(Settings(_env_file=None).mfa_previous_keys) == 2

    monkeypatch.setenv("MFA_ENCRYPTION_KEYS_PREVIOUS", f"{OLD},not-a-key")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)

    monkeypatch.delenv("MFA_ENCRYPTION_KEY")
    monkeypatch.setenv("MFA_ENCRYPTION_KEYS_PREVIOUS", OLD)
    with pytest.raises(ValidationError):  # previous keys need a primary key
        Settings(_env_file=None)


def _store_secret(client, uid, token):
    with client.session_factory() as db:
        db.get(User, uid).mfa_secret_enc = token
        db.commit()


def _secret_of(client, uid):
    with client.session_factory() as db:
        return db.get(User, uid).mfa_secret_enc


def test_cli_rotates_all_secrets(client, monkeypatch):
    use_keys(monkeypatch, OLD)
    uid = make_user(client, email="a@example.com", role=Role.TECHNICIAN)
    _store_secret(client, uid, crypto.encrypt("secret-a"))
    plain = make_user(client, email="b@example.com", role=Role.REQUESTER)  # no MFA secret: untouched

    use_keys(monkeypatch, NEW, [OLD])
    monkeypatch.setattr(cli, "SessionLocal", client.session_factory)
    assert cli.rotate_mfa_keys() == 0

    use_keys(monkeypatch, NEW)  # old key no longer needed
    assert crypto.decrypt(_secret_of(client, uid)) == "secret-a"
    assert _secret_of(client, plain) is None


def test_cli_reports_undecryptable_secrets_but_rotates_the_rest(client, monkeypatch, capsys):
    use_keys(monkeypatch, OLD)
    good = make_user(client, email="a@example.com", role=Role.TECHNICIAN)
    bad = make_user(client, email="b@example.com", role=Role.TECHNICIAN)
    _store_secret(client, good, crypto.encrypt("secret-a"))
    _store_secret(client, bad, "corrupt-token")

    use_keys(monkeypatch, NEW, [OLD])
    monkeypatch.setattr(cli, "SessionLocal", client.session_factory)
    assert cli.rotate_mfa_keys() == 1
    assert str(bad) in capsys.readouterr().err

    use_keys(monkeypatch, NEW)
    assert crypto.decrypt(_secret_of(client, good)) == "secret-a"
    assert _secret_of(client, bad) == "corrupt-token"