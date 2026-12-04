import jwt
import pytest

from app.core.config import get_settings
from app.core.tokens import ALGORITHM, ISSUER, create_access_token
from app.models.user import Role, User
from tests.test_auth import PASSWORD, login, make_user


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def me(client, token):
    return client.get("/users/me", headers=auth(token)).status_code


def test_access_token_carries_token_version(client):
    uid = make_user(client)
    token = login(client).json()["access_token"]
    claims = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM], issuer=ISSUER)
    assert claims["tv"] == 0
    with client.session_factory() as db:
        assert db.get(User, uid).token_version == 0


def test_password_change_revokes_the_current_access_token(client):
    make_user(client)
    token = login(client).json()["access_token"]
    assert me(client, token) == 200
    r = client.post(
        "/users/me/password",
        json={"current_password": PASSWORD, "new_password": "another-long-password-456"},
        headers=auth(token),
    )
    assert r.status_code == 204
    assert me(client, token) == 401  # previously valid for up to 15 more minutes
    assert "access_token" in login(client, password="another-long-password-456").json()


def test_admin_password_reset_revokes_victims_access_token(client):
    make_user(client, email="admin@example.com", role=Role.ADMIN)
    admin = login(client, email="admin@example.com").json()["access_token"]
    victim_id = make_user(client, email="v@example.com")
    victim = login(client, email="v@example.com").json()["access_token"]
    assert me(client, victim) == 200
    r = client.post(
        f"/users/{victim_id}/reset-password",
        json={"new_password": "reset-by-admin-long-pass-1"},
        headers=auth(admin),
    )
    assert r.status_code == 204
    assert me(client, victim) == 401
    assert me(client, admin) == 200  # the admin's own session is untouched


def test_token_issued_before_versioning_is_accepted_until_bump(client):
    uid = make_user(client)
    legacy = jwt.encode(  # no "tv" claim, like tokens minted before this feature
        {"sub": str(uid), "iss": ISSUER, "iat": 1, "exp": 9999999999, "typ": "access"},
        get_settings().secret_key,
        algorithm=ALGORITHM,
    )
    assert me(client, legacy) == 200
    with client.session_factory() as db:
        db.get(User, uid).token_version = 1
        db.commit()
    assert me(client, legacy) == 401


@pytest.mark.parametrize("bad", ["abc", None, [1]])
def test_malformed_version_claim_is_rejected(client, bad):
    uid = make_user(client)
    token = jwt.encode(
        {"sub": str(uid), "iss": ISSUER, "iat": 1, "exp": 9999999999, "typ": "access", "tv": bad},
        get_settings().secret_key,
        algorithm=ALGORITHM,
    )
    assert me(client, token) == 401


def test_create_access_token_default_version_is_zero():
    import uuid

    token, _ = create_access_token(uuid.uuid4())
    assert jwt.decode(token, options={"verify_signature": False})["tv"] == 0