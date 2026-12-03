import pytest
from sqlalchemy import select

from app.core import totp
from app.core.config import get_settings
from app.core.tokens import create_enrollment_token
from app.models.refresh_token import RefreshToken
from app.models.user import Role, User
from tests.test_auth import EMAIL, ORIGIN, PASSWORD, login, make_user


@pytest.fixture()
def enforced(monkeypatch):
    monkeypatch.setattr(get_settings(), "mfa_required_for_staff", True)


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def enrol(client, token, code_offset=0):
    r = client.post("/auth/mfa-enrollment/setup", json={"enrollment_token": token})
    assert r.status_code == 200, r.text
    secret = r.json()["secret"]
    code = totp.code_at(secret, totp.current_step() + code_offset)
    return secret, client.post("/auth/mfa-enrollment/enable", json={"enrollment_token": token, "code": code})


def test_policy_defaults_by_environment(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "mfa_required_for_staff", None)
    monkeypatch.setattr(s, "environment", "development")
    assert s.staff_mfa_enforced is False
    monkeypatch.setattr(s, "environment", "production")
    assert s.staff_mfa_enforced is True
    monkeypatch.setattr(s, "mfa_required_for_staff", False)
    assert s.staff_mfa_enforced is False


@pytest.mark.parametrize("role", [Role.TECHNICIAN, Role.ADMIN])
def test_staff_without_mfa_gets_no_session_only_enrollment_challenge(client, enforced, role):
    make_user(client, role=role)
    r = login(client)
    body = r.json()
    assert r.status_code == 200 and body["mfa_enrollment_required"] is True
    assert "access_token" not in body and "set-cookie" not in r.headers
    assert client.get("/users/me", headers=auth(body["enrollment_token"])).status_code == 401


def test_requesters_are_not_forced(client, enforced):
    make_user(client, role=Role.REQUESTER)
    assert "access_token" in login(client).json()


def test_enforcement_off_keeps_old_behaviour(client):
    make_user(client, role=Role.TECHNICIAN)
    assert "access_token" in login(client).json()


def test_forced_enrolment_issues_session_and_recovery_codes(client, enforced):
    uid = make_user(client, role=Role.TECHNICIAN)
    token = login(client).json()["enrollment_token"]
    _, r = enrol(client, token)
    body = r.json()
    assert r.status_code == 200 and len(body["recovery_codes"]) == 10
    assert "httponly" in r.headers["set-cookie"].lower() and r.headers["cache-control"] == "no-store"
    assert client.get("/users/me", headers=auth(body["access_token"])).json()["mfa_enabled"] is True
    # Next login goes through the normal second step.
    assert login(client).json()["mfa_required"] is True
    with client.session_factory() as db:
        assert db.get(User, uid).mfa_enabled


def test_enrollment_rejects_bad_code_garbage_and_wrong_token_type(client, enforced):
    uid = make_user(client, role=Role.TECHNICIAN)
    token = login(client).json()["enrollment_token"]
    client.post("/auth/mfa-enrollment/setup", json={"enrollment_token": token})
    r = client.post("/auth/mfa-enrollment/enable", json={"enrollment_token": token, "code": "000000"})
    assert r.status_code == 422
    for bad in ("garbage", "x" * 10):
        assert client.post("/auth/mfa-enrollment/setup", json={"enrollment_token": bad}).status_code == 401
    from app.core.tokens import create_mfa_token
    assert client.post("/auth/mfa-enrollment/setup", json={"enrollment_token": create_mfa_token(uid)[0]}).status_code == 401


def test_enrollment_token_unusable_when_not_required_or_inactive(client, monkeypatch):
    uid = make_user(client, role=Role.TECHNICIAN)
    token, _ = create_enrollment_token(uid)
    # Policy off -> token is useless.
    assert client.post("/auth/mfa-enrollment/setup", json={"enrollment_token": token}).status_code == 401
    monkeypatch.setattr(get_settings(), "mfa_required_for_staff", True)
    with client.session_factory() as db:
        db.get(User, uid).is_active = False
        db.commit()
    assert client.post("/auth/mfa-enrollment/setup", json={"enrollment_token": token}).status_code == 401


def test_enrollment_token_unusable_after_enrolment(client, enforced):
    make_user(client, role=Role.TECHNICIAN)
    token = login(client).json()["enrollment_token"]
    enrol(client, token)
    # Already enrolled: an attacker replaying the token cannot overwrite the secret.
    assert client.post("/auth/mfa-enrollment/setup", json={"enrollment_token": token}).status_code == 401


def test_wrong_password_never_reaches_enrollment(client, enforced):
    make_user(client, role=Role.TECHNICIAN)
    r = login(client, password="wrong-password-123")
    assert r.status_code == 401 and "enrollment_token" not in r.text


def test_refresh_is_refused_for_unenrolled_staff_when_policy_turns_on(client, monkeypatch):
    uid = make_user(client, role=Role.TECHNICIAN)
    assert login(client).status_code == 200  # policy off: normal session + cookie
    assert client.post("/auth/refresh", headers=ORIGIN).status_code == 200
    monkeypatch.setattr(get_settings(), "mfa_required_for_staff", True)
    assert client.post("/auth/refresh", headers=ORIGIN).status_code == 401
    with client.session_factory() as db:
        assert all(t.revoked_at for t in db.scalars(select(RefreshToken).where(RefreshToken.user_id == uid)))


def test_enrolled_staff_cannot_disable_mfa_when_required(client, enforced):
    make_user(client, role=Role.TECHNICIAN)
    token = login(client).json()["enrollment_token"]
    secret, r = enrol(client, token)
    h = auth(r.json()["access_token"])
    status = client.get("/users/me/mfa", headers=h).json()
    assert status["enabled"] is True and status["required"] is True
    code = totp.code_at(secret, totp.current_step() + 1)
    r = client.post("/users/me/mfa/disable", json={"password": PASSWORD, "code": code}, headers=h)
    assert r.status_code == 403


def test_policy_does_not_apply_to_requesters(client, enforced):
    make_user(client, email="req@example.com", role=Role.REQUESTER)
    h = auth(login(client, email="req@example.com").json()["access_token"])
    client.post("/users/me/mfa/setup", json={"password": PASSWORD}, headers=h)
    assert client.get("/users/me/mfa", headers=h).json()["required"] is False


def test_admin_reset_forces_reenrolment_on_next_login(client, enforced):
    admin_id = make_user(client, email="admin@example.com", role=Role.ADMIN)
    admin_tok = login(client, email="admin@example.com").json()["enrollment_token"]
    _, r = enrol(client, admin_tok)
    admin_h = auth(r.json()["access_token"])

    uid = make_user(client, email=EMAIL, role=Role.TECHNICIAN)
    enrol(client, login(client).json()["enrollment_token"])
    assert client.post(f"/users/{uid}/mfa/reset", headers=admin_h).status_code == 204
    assert login(client).json()["mfa_enrollment_required"] is True
    assert admin_id != uid


def test_enrollment_setup_returns_qr_matrix(client, enforced):
    make_user(client, role=Role.TECHNICIAN)
    token = login(client).json()["enrollment_token"]
    r = client.post("/auth/mfa-enrollment/setup", json={"enrollment_token": token})
    assert r.status_code == 200 and r.json()["qr_rows"] and r.headers["cache-control"] == "no-store"