from datetime import timedelta

from sqlalchemy import select

from app.core import crypto, totp
from app.core.tokens import create_access_token, create_mfa_token
from app.models.mfa import MfaRecoveryCode
from app.models.refresh_token import RefreshToken
from app.models.user import Role, User
from tests.test_auth import EMAIL, PASSWORD, login, make_user


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def session_for(client, email=EMAIL, role=Role.REQUESTER):
    uid = make_user(client, email=email, role=role)
    return uid, auth(login(client, email=email).json()["access_token"])


def secret_of(client, uid):
    with client.session_factory() as db:
        return crypto.decrypt(db.get(User, uid).mfa_secret_enc)


def enable_mfa(client, uid, headers):
    r = client.post("/users/me/mfa/setup", json={"password": PASSWORD}, headers=headers)
    assert r.status_code == 200
    secret = secret_of(client, uid)
    # match_step uses the real clock: use the code for the current step
    code = totp.code_at(secret, totp.current_step())
    r = client.post("/users/me/mfa/enable", json={"code": code}, headers=headers)
    assert r.status_code == 200, r.text
    return secret, r.json()["recovery_codes"], code


def fresh_code(secret, last_used):
    """A valid code for a step later than `last_used` but within the accepted window."""
    step = totp.current_step() + 1
    assert step > last_used
    return totp.code_at(secret, step), step


def test_setup_requires_password_and_returns_uri(client):
    uid, h = session_for(client)
    r = client.post("/users/me/mfa/setup", json={"password": "wrong-password-123"}, headers=h)
    assert r.status_code == 422
    r = client.post("/users/me/mfa/setup", json={"password": PASSWORD}, headers=h)
    body = r.json()
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert body["otpauth_uri"].startswith("otpauth://totp/") and body["secret"] in body["otpauth_uri"]
    with client.session_factory() as db:
        u = db.get(User, uid)
        assert not u.mfa_enabled and body["secret"] not in u.mfa_secret_enc  # encrypted, still pending


def test_enable_with_bad_code_fails_and_good_code_returns_recovery_codes(client):
    uid, h = session_for(client)
    client.post("/users/me/mfa/setup", json={"password": PASSWORD}, headers=h)
    assert client.post("/users/me/mfa/enable", json={"code": "000000"}, headers=h).status_code == 422
    secret = secret_of(client, uid)
    r = client.post("/users/me/mfa/enable", json={"code": totp.code_at(secret, totp.current_step())}, headers=h)
    codes = r.json()["recovery_codes"]
    assert r.status_code == 200 and len(codes) == 10 and len(set(codes)) == 10
    assert client.get("/users/me", headers=h).json()["mfa_enabled"] is True
    assert client.get("/users/me/mfa", headers=h).json() == {"enabled": True, "required": False, "recovery_codes_left": 10}
    with client.session_factory() as db:
        hashes = set(db.scalars(select(MfaRecoveryCode.code_hash)))
    assert not any(c.replace("-", "") in hashes for c in codes)  # only hashes stored


def test_enable_without_setup_and_double_enable_rejected(client):
    uid, h = session_for(client)
    assert client.post("/users/me/mfa/enable", json={"code": "123456"}, headers=h).status_code == 422
    enable_mfa(client, uid, h)
    assert client.post("/users/me/mfa/setup", json={"password": PASSWORD}, headers=h).status_code == 409
    assert client.post("/users/me/mfa/enable", json={"code": "123456"}, headers=h).status_code == 409


def test_login_with_mfa_requires_second_step(client):
    uid, h = session_for(client)
    secret, _, used_code = enable_mfa(client, uid, h)

    r = login(client)
    body = r.json()
    assert r.status_code == 200 and body["mfa_required"] is True
    assert "access_token" not in body and "set-cookie" not in r.headers

    # The challenge token is not an access token.
    assert client.get("/users/me", headers=auth(body["mfa_token"])).status_code == 401

    # The code used at enrolment cannot be replayed.
    r = client.post("/auth/login/mfa", json={"mfa_token": body["mfa_token"], "code": used_code})
    assert r.status_code == 401

    code, _ = fresh_code(secret, totp.current_step())
    r = client.post("/auth/login/mfa", json={"mfa_token": body["mfa_token"], "code": code})
    assert r.status_code == 200 and r.json()["access_token"]
    assert "httponly" in r.headers["set-cookie"].lower()
    assert r.headers["cache-control"] == "no-store"


def test_totp_code_cannot_be_replayed(client):
    uid, h = session_for(client)
    secret, _, _ = enable_mfa(client, uid, h)
    code, _ = fresh_code(secret, totp.current_step())
    token = login(client).json()["mfa_token"]
    assert client.post("/auth/login/mfa", json={"mfa_token": token, "code": code}).status_code == 200
    token = login(client).json()["mfa_token"]
    assert client.post("/auth/login/mfa", json={"mfa_token": token, "code": code}).status_code == 401


def test_mfa_token_rejected_when_garbage_expired_or_wrong_type(client):
    uid, h = session_for(client)
    enable_mfa(client, uid, h)
    for bad in ("garbage", create_access_token(uid)[0]):
        r = client.post("/auth/login/mfa", json={"mfa_token": bad, "code": "123456"})
        assert r.status_code == 401 and r.json() == {"detail": "Invalid credentials"}


def test_recovery_code_is_single_use_and_case_insensitive(client):
    uid, h = session_for(client)
    _, codes, _ = enable_mfa(client, uid, h)
    tok = login(client).json()["mfa_token"]
    r = client.post("/auth/login/mfa", json={"mfa_token": tok, "code": codes[0].lower()})
    assert r.status_code == 200
    tok = login(client).json()["mfa_token"]
    assert client.post("/auth/login/mfa", json={"mfa_token": tok, "code": codes[0]}).status_code == 401
    assert client.get("/users/me/mfa", headers=h).json()["recovery_codes_left"] == 9


def test_wrong_codes_are_rate_limited_per_user(client):
    uid, h = session_for(client)
    enable_mfa(client, uid, h)
    tok = login(client).json()["mfa_token"]
    statuses = [
        client.post("/auth/login/mfa", json={"mfa_token": tok, "code": "000000"}).status_code
        for _ in range(7)
    ]
    assert statuses[:5] == [401] * 5 and statuses[5] == 429
    assert "retry-after" in client.post("/auth/login/mfa", json={"mfa_token": tok, "code": "000000"}).headers


def test_inactive_user_cannot_finish_mfa_login(client):
    uid, h = session_for(client)
    secret, _, _ = enable_mfa(client, uid, h)
    tok = login(client).json()["mfa_token"]
    with client.session_factory() as db:
        db.get(User, uid).is_active = False
        db.commit()
    code, _ = fresh_code(secret, totp.current_step())
    assert client.post("/auth/login/mfa", json={"mfa_token": tok, "code": code}).status_code == 401


def test_disable_requires_password_and_code_and_revokes_sessions(client):
    uid, h = session_for(client)
    secret, codes, _ = enable_mfa(client, uid, h)
    code, _ = fresh_code(secret, totp.current_step())
    assert client.post("/users/me/mfa/disable", json={"password": "wrong-password-123", "code": code}, headers=h).status_code == 422
    assert client.post("/users/me/mfa/disable", json={"password": PASSWORD, "code": "000000"}, headers=h).status_code == 422
    r = client.post("/users/me/mfa/disable", json={"password": PASSWORD, "code": codes[0]}, headers=h)
    assert r.status_code == 204
    with client.session_factory() as db:
        u = db.get(User, uid)
        assert not u.mfa_enabled and u.mfa_secret_enc is None
        assert db.scalars(select(MfaRecoveryCode)).first() is None
        assert all(t.revoked_at for t in db.scalars(select(RefreshToken)))
    assert "access_token" in login(client).json()


def test_regenerate_recovery_codes_invalidates_old_ones(client):
    uid, h = session_for(client)
    secret, old, _ = enable_mfa(client, uid, h)
    code, _ = fresh_code(secret, totp.current_step())
    r = client.post("/users/me/mfa/recovery-codes", json={"password": PASSWORD, "code": code}, headers=h)
    new = r.json()["recovery_codes"]
    assert r.status_code == 200 and len(new) == 10 and not set(new) & set(old)
    tok = login(client).json()["mfa_token"]
    assert client.post("/auth/login/mfa", json={"mfa_token": tok, "code": old[0]}).status_code == 401


def test_mfa_endpoints_require_authentication(client):
    for path in ("setup", "enable", "disable", "recovery-codes"):
        assert client.post(f"/users/me/mfa/{path}", json={}).status_code == 401
    assert client.get("/users/me/mfa").status_code == 401


def test_endpoints_reject_unknown_fields(client):
    _, h = session_for(client)
    r = client.post("/users/me/mfa/setup", json={"password": PASSWORD, "extra": 1}, headers=h)
    assert r.status_code == 422


def test_admin_can_reset_other_users_mfa_but_not_own(client):
    admin_id, admin_h = session_for(client, "admin@example.com", Role.ADMIN)
    uid, h = session_for(client, "tech@example.com", Role.TECHNICIAN)
    enable_mfa(client, uid, h)

    assert client.post(f"/users/{admin_id}/mfa/reset", headers=admin_h).status_code == 403
    assert client.post(f"/users/{uid}/mfa/reset", headers=h).status_code == 403  # non-admin
    assert client.post(f"/users/{uid}/mfa/reset", headers=admin_h).status_code == 204
    assert client.post(f"/users/{uid}/mfa/reset", headers=admin_h).status_code == 409  # already off
    assert client.post("/users/00000000-0000-0000-0000-000000000000/mfa/reset", headers=admin_h).status_code == 404
    assert "access_token" in login(client, "tech@example.com").json()


def test_users_list_exposes_mfa_flag(client):
    _, admin_h = session_for(client, "admin@example.com", Role.ADMIN)
    items = client.get("/users", headers=admin_h).json()["items"]
    assert items[0]["mfa_enabled"] is False


def test_cli_reset_mfa(client, monkeypatch):
    from app import cli

    uid, h = session_for(client)
    enable_mfa(client, uid, h)
    monkeypatch.setattr(cli, "SessionLocal", client.session_factory)
    assert cli.reset_mfa(EMAIL) == 0
    assert cli.reset_mfa("ghost@example.com") == 1
    with client.session_factory() as db:
        assert not db.get(User, uid).mfa_enabled


def test_mfa_token_expires(client):
    uid, h = session_for(client)
    enable_mfa(client, uid, h)
    import jwt

    from app.core.config import get_settings
    from app.core.tokens import ALGORITHM

    token, _ = create_mfa_token(uid)
    claims = jwt.decode(token, options={"verify_signature": False})
    claims["exp"] = claims["iat"] - int(timedelta(minutes=1).total_seconds())
    expired = jwt.encode(claims, get_settings().secret_key, algorithm=ALGORITHM)
    assert client.post("/auth/login/mfa", json={"mfa_token": expired, "code": "123456"}).status_code == 401


def test_setup_returns_scannable_qr_matrix(client):
    from app.core.qr import qr_rows

    _, h = session_for(client)
    body = client.post("/users/me/mfa/setup", json={"password": PASSWORD}, headers=h).json()
    rows = body["qr_rows"]
    assert rows == qr_rows(body["otpauth_uri"])
    assert len(rows) >= 21 and all(len(r) == len(rows) and set(r) <= {"0", "1"} for r in rows)