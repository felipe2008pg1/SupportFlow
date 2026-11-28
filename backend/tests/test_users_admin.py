import uuid

import pytest

from app.models.refresh_token import RefreshToken
from app.models.user import Role, User
from app.services import users as service
from app.services.errors import Conflict
from tests.test_tickets import PASSWORD, Actor, new_ticket

NEW_PW = "another long passphrase 42"


@pytest.fixture()
def w(client):
    class W:
        pass

    o = W()
    o.client = client
    o.admin = Actor(client, "admin@example.com", Role.ADMIN)
    o.admin2 = Actor(client, "admin2@example.com", Role.ADMIN)
    o.tech = Actor(client, "tech@example.com", Role.TECHNICIAN)
    o.alice = Actor(client, "alice@example.com", Role.REQUESTER)
    return o


def create(actor, **kw):
    body = {"email": "new@example.com", "password": PASSWORD, **kw}
    return actor.req("POST", "/users", json=body)


def login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    client.cookies.clear()
    return r


def test_only_admin_manages_users(w):
    for actor in (w.tech, w.alice):
        assert create(actor).status_code == 403
        assert actor.req("GET", "/users").status_code == 403
        assert actor.req("GET", f"/users/{w.alice.id}").status_code == 403
        assert actor.req("PATCH", f"/users/{w.alice.id}", json={"role": "admin"}).status_code == 403
        assert actor.req("POST", f"/users/{w.alice.id}/reset-password", json={"new_password": NEW_PW}).status_code == 403
    assert w.client.get("/users").status_code == 401


def test_create_user_and_login(w):
    r = create(w.admin, email="New@Example.com", role="technician")
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "new@example.com" and body["role"] == "technician" and "password" not in str(body)
    assert login(w.client, "new@example.com", PASSWORD).status_code == 200


def test_create_user_validation(w):
    assert create(w.admin, password="short").status_code == 422
    assert create(w.admin, password="x" * 129).status_code == 422
    assert create(w.admin, role="root").status_code == 422
    assert create(w.admin, email="not-an-email").status_code == 422
    assert create(w.admin, is_active=False).status_code == 422  # extra field
    assert create(w.admin).status_code == 201
    assert create(w.admin, email="NEW@example.com").status_code == 409


def test_list_filter_search_paginate(w):
    a = w.admin
    assert a.req("GET", "/users").json()["total"] == 4
    assert a.req("GET", "/users?role=admin").json()["total"] == 2
    assert a.req("GET", "/users?q=ALI").json()["total"] == 1
    assert a.req("GET", "/users?q=%25").json()["total"] == 0  # wildcard is escaped, not interpreted
    assert len(a.req("GET", "/users?limit=1&offset=3").json()["items"]) == 1
    for bad in ("limit=0", "limit=101", "offset=-1", "role=nope", "q="):
        assert a.req("GET", f"/users?{bad}").status_code == 422, bad
    assert "hashed_password" not in a.req("GET", "/users").text


def test_get_user(w):
    assert w.admin.req("GET", f"/users/{w.alice.id}").json()["email"] == "alice@example.com"
    assert w.admin.req("GET", f"/users/{uuid.uuid4()}").status_code == 404
    assert w.admin.req("GET", "/users/not-a-uuid").status_code == 422


def test_update_role_and_validation(w):
    url = f"/users/{w.alice.id}"
    assert w.admin.req("PATCH", url, json={}).status_code == 422
    assert w.admin.req("PATCH", url, json={"role": "root"}).status_code == 422
    assert w.admin.req("PATCH", url, json={"email": "x@y.com"}).status_code == 422
    assert w.admin.req("PATCH", f"/users/{uuid.uuid4()}", json={"role": "admin"}).status_code == 404
    r = w.admin.req("PATCH", url, json={"role": "technician"})
    assert r.status_code == 200 and r.json()["role"] == "technician"


def test_cannot_modify_self(w):
    url = f"/users/{w.admin.id}"
    assert w.admin.req("PATCH", url, json={"role": "requester"}).status_code == 403
    assert w.admin.req("PATCH", url, json={"is_active": False}).status_code == 403


def test_deactivation_blocks_access_and_kills_sessions(w):
    client = w.client
    assert login(client, "alice@example.com", PASSWORD).status_code == 200  # creates refresh token
    assert w.admin.req("PATCH", f"/users/{w.alice.id}", json={"is_active": False}).status_code == 200
    assert w.alice.req("GET", "/users/me").status_code == 401  # existing access token dead immediately
    assert login(client, "alice@example.com", PASSWORD).status_code == 401
    with client.session_factory() as db:
        assert all(t.revoked_at for t in db.query(RefreshToken).filter_by(user_id=uuid.UUID(w.alice.id)))
    assert w.admin.req("PATCH", f"/users/{w.alice.id}", json={"is_active": True}).status_code == 200
    assert login(client, "alice@example.com", PASSWORD).status_code == 200


def test_last_admin_cannot_be_removed(w):
    with w.client.session_factory() as db:
        admin2 = db.get(User, uuid.UUID(w.admin2.id))
        admin2.is_active = False  # leave `admin` as the only active admin
        db.commit()
        actor = db.get(User, uuid.UUID(w.tech.id))  # any other user acting
        for kwargs in ({"role": Role.REQUESTER, "is_active": None}, {"role": None, "is_active": False}):
            with pytest.raises(Conflict):
                service.update_user(db, actor, uuid.UUID(w.admin.id), **kwargs)
        assert db.get(User, uuid.UUID(w.admin.id)).role is Role.ADMIN


def test_admin_can_demote_another_admin_when_two_exist(w):
    r = w.admin.req("PATCH", f"/users/{w.admin2.id}", json={"role": "technician"})
    assert r.status_code == 200


def test_losing_staff_role_releases_assigned_tickets(w):
    tid = new_ticket(w.alice)["id"]
    assert w.tech.req("POST", f"/tickets/{tid}/status", json={"status": "in_progress"}).status_code == 200
    assert w.admin.req("GET", f"/tickets/{tid}").json()["assignee"]["id"] == w.tech.id
    assert w.admin.req("PATCH", f"/users/{w.tech.id}", json={"role": "requester"}).status_code == 200
    t = w.admin.req("GET", f"/tickets/{tid}").json()
    assert t["assignee"] is None and t["status"] == "in_progress"
    kinds = [e["event_type"] for e in w.admin.req("GET", f"/tickets/{tid}/events").json()]
    assert kinds[-1] == "assigned"


def test_role_change_forces_relogin(w):
    assert login(w.client, "tech@example.com", PASSWORD).status_code == 200
    w.admin.req("PATCH", f"/users/{w.tech.id}", json={"role": "admin"})
    with w.client.session_factory() as db:
        assert all(t.revoked_at for t in db.query(RefreshToken).filter_by(user_id=uuid.UUID(w.tech.id)))


def test_change_own_password(w):
    client = w.client
    assert login(client, "alice@example.com", PASSWORD).status_code == 200
    url = "/users/me/password"
    bad = w.alice.req("POST", url, json={"current_password": "wrong-password-1", "new_password": NEW_PW})
    assert bad.status_code == 422
    assert w.alice.req("POST", url, json={"current_password": PASSWORD, "new_password": PASSWORD}).status_code == 422
    assert w.alice.req("POST", url, json={"current_password": PASSWORD, "new_password": "short"}).status_code == 422
    assert w.alice.req("POST", url, json={"current_password": PASSWORD, "new_password": NEW_PW}).status_code == 204
    assert login(client, "alice@example.com", PASSWORD).status_code == 401
    assert login(client, "alice@example.com", NEW_PW).status_code == 200
    with client.session_factory() as db:
        old = db.query(RefreshToken).filter_by(user_id=uuid.UUID(w.alice.id)).order_by(RefreshToken.created_at).first()
        assert old.revoked_at is not None


def test_change_password_is_rate_limited(w):
    url = "/users/me/password"
    body = {"current_password": "wrong-password-1", "new_password": NEW_PW}
    for _ in range(5):
        assert w.alice.req("POST", url, json=body).status_code == 422
    r = w.alice.req("POST", url, json={"current_password": PASSWORD, "new_password": NEW_PW})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_admin_reset_password(w):
    assert login(w.client, "alice@example.com", PASSWORD).status_code == 200
    url = f"/users/{w.alice.id}/reset-password"
    assert w.admin.req("POST", url, json={"new_password": "short"}).status_code == 422
    assert w.admin.req("POST", f"/users/{uuid.uuid4()}/reset-password", json={"new_password": NEW_PW}).status_code == 404
    assert w.admin.req("POST", url, json={"new_password": NEW_PW}).status_code == 204
    assert login(w.client, "alice@example.com", PASSWORD).status_code == 401
    assert login(w.client, "alice@example.com", NEW_PW).status_code == 200
