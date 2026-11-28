import uuid

import pytest

from app.core.security import hash_password
from app.models.user import Role, User

PASSWORD = "correct horse battery staple"


class Actor:
    def __init__(self, client, email, role):
        self.client = client
        with client.session_factory() as db:
            u = User(email=email, hashed_password=hash_password(PASSWORD), role=role)
            db.add(u)
            db.commit()
            self.id = str(u.id)
        r = client.post("/auth/login", json={"email": email, "password": PASSWORD})
        client.cookies.clear()
        self.h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    def req(self, method, url, **kw):
        return self.client.request(method, url, headers=self.h, **kw)


@pytest.fixture()
def world(client):
    class W:
        pass

    w = W()
    w.client = client
    w.alice = Actor(client, "alice@example.com", Role.REQUESTER)
    w.bob = Actor(client, "bob@example.com", Role.REQUESTER)
    w.tech1 = Actor(client, "t1@example.com", Role.TECHNICIAN)
    w.tech2 = Actor(client, "t2@example.com", Role.TECHNICIAN)
    w.admin = Actor(client, "admin@example.com", Role.ADMIN)
    return w


def new_ticket(actor, **kw):
    body = {"title": "Printer broken", "description": "Does not print", **kw}
    r = actor.req("POST", "/tickets", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_requires_auth(client):
    assert client.get("/tickets").status_code == 401
    assert client.post("/tickets", json={"title": "abc", "description": "x"}).status_code == 401


def test_create_defaults_and_ownership(world):
    t = new_ticket(world.alice)
    assert t["status"] == "open" and t["priority"] == "medium"
    assert t["requester"]["id"] == world.alice.id and t["assignee"] is None


def test_create_rejects_bad_input(world):
    a = world.alice
    for body in (
        {"title": "ab", "description": "x"},
        {"title": "x" * 201, "description": "x"},
        {"title": "ok title", "description": ""},
        {"title": "ok title", "description": "x" * 10001},
        {"title": "ok title", "description": "x", "priority": "urgent"},
        {"title": "ok title", "description": "x", "requester_id": world.bob.id},
        {"title": "ok title", "description": "x", "status": "closed"},
    ):
        assert a.req("POST", "/tickets", json=body).status_code == 422, body


def test_requester_cannot_set_critical_but_staff_can(world):
    r = world.alice.req("POST", "/tickets", json={"title": "abc", "description": "x", "priority": "critical"})
    assert r.status_code == 403
    assert new_ticket(world.tech1, priority="critical")["priority"] == "critical"


def test_idor_requester_cannot_see_others_tickets(world):
    t = new_ticket(world.alice)
    tid = t["id"]
    for call in (
        ("GET", f"/tickets/{tid}", {}),
        ("GET", f"/tickets/{tid}/comments", {}),
        ("POST", f"/tickets/{tid}/comments", {"json": {"body": "hi"}}),
        ("POST", f"/tickets/{tid}/status", {"json": {"status": "closed"}}),
    ):
        r = world.bob.req(call[0], call[1], **call[2])
        assert r.status_code == 404, call
    assert world.bob.req("GET", "/tickets").json()["total"] == 0
    assert world.alice.req("GET", "/tickets").json()["total"] == 1
    assert world.bob.req("GET", f"/tickets/{uuid.uuid4()}").status_code == 404


def test_technician_visibility(world):
    t = new_ticket(world.alice)
    tid = t["id"]
    assert world.tech1.req("GET", f"/tickets/{tid}").status_code == 200  # unassigned
    assert world.tech1.req("POST", f"/tickets/{tid}/assign", json={"assignee_id": world.tech1.id}).status_code == 200
    assert world.tech2.req("GET", f"/tickets/{tid}").status_code == 404  # now tech1's
    assert world.tech2.req("GET", "/tickets").json()["total"] == 0
    assert world.admin.req("GET", f"/tickets/{tid}").status_code == 200


def test_assignment_rules(world):
    tid = new_ticket(world.alice)["id"]
    url = f"/tickets/{tid}/assign"
    assert world.alice.req("POST", url, json={"assignee_id": world.tech1.id}).status_code == 403
    assert world.tech1.req("POST", url, json={"assignee_id": world.tech2.id}).status_code == 403
    assert world.admin.req("POST", url, json={"assignee_id": world.alice.id}).status_code == 422
    assert world.admin.req("POST", url, json={"assignee_id": str(uuid.uuid4())}).status_code == 422
    assert world.admin.req("POST", url, json={"assignee_id": world.tech2.id}).status_code == 200
    assert world.tech1.req("POST", url, json={"assignee_id": None}).status_code == 404  # can't even see it
    assert world.tech2.req("POST", url, json={"assignee_id": None}).status_code == 200
    assert world.admin.req("POST", url, json={"assignee": world.tech1.id}).status_code == 422


def test_requester_status_transitions(world):
    tid = new_ticket(world.alice)["id"]
    url = f"/tickets/{tid}/status"
    assert world.alice.req("POST", url, json={"status": "in_progress"}).status_code == 403
    assert world.alice.req("POST", url, json={"status": "resolved"}).status_code == 409
    assert world.alice.req("POST", url, json={"status": "closed"}).status_code == 200  # cancel
    assert world.alice.req("POST", url, json={"status": "open"}).status_code == 409  # closed is final


def test_staff_workflow_and_state_machine(world):
    tid = new_ticket(world.alice)["id"]
    url = f"/tickets/{tid}/status"
    t1 = world.tech1
    assert t1.req("POST", url, json={"status": "resolved"}).status_code == 409  # open -> resolved invalid
    assert t1.req("POST", url, json={"status": "open"}).status_code == 409  # same status
    r = t1.req("POST", url, json={"status": "in_progress"})
    assert r.status_code == 200 and r.json()["assignee"]["id"] == t1.id  # auto-claim
    assert t1.req("POST", url, json={"status": "resolved"}).json()["resolved_at"] is not None
    assert world.alice.req("POST", url, json={"status": "open"}).json()["resolved_at"] is None  # reopen
    assert t1.req("POST", url, json={"status": "bogus"}).status_code == 422
    t1.req("POST", url, json={"status": "in_progress"})
    t1.req("POST", url, json={"status": "resolved"})
    assert world.alice.req("POST", url, json={"status": "closed"}).status_code == 200
    assert t1.req("POST", url, json={"status": "open"}).status_code == 409
    assert t1.req("POST", f"/tickets/{tid}/comments", json={"body": "late"}).status_code == 409
    assert t1.req("PATCH", f"/tickets/{tid}", json={"priority": "high"}).status_code == 409


def test_priority_update_staff_only(world):
    tid = new_ticket(world.alice)["id"]
    assert world.alice.req("PATCH", f"/tickets/{tid}", json={"priority": "high"}).status_code == 403
    r = world.tech1.req("PATCH", f"/tickets/{tid}", json={"priority": "high"})
    assert r.status_code == 200 and r.json()["priority"] == "high"
    assert world.tech1.req("PATCH", f"/tickets/{tid}", json={"title": "x"}).status_code == 422


def test_internal_comments_hidden_from_requester(world):
    tid = new_ticket(world.alice)["id"]
    url = f"/tickets/{tid}/comments"
    assert world.alice.req("POST", url, json={"body": "public q"}).status_code == 201
    assert world.alice.req("POST", url, json={"body": "sneaky", "internal": True}).status_code == 403
    assert world.tech1.req("POST", url, json={"body": "note", "internal": True}).status_code == 201
    assert world.tech1.req("POST", url, json={"body": "   "}).status_code == 422
    assert world.tech1.req("POST", url, json={"body": "x" * 5001}).status_code == 422
    assert [c["body"] for c in world.alice.req("GET", url).json()] == ["public q"]
    assert len(world.tech1.req("GET", url).json()) == 2


def test_events_audit_trail_staff_only(world):
    tid = new_ticket(world.alice)["id"]
    world.tech1.req("POST", f"/tickets/{tid}/status", json={"status": "in_progress"})
    assert world.alice.req("GET", f"/tickets/{tid}/events").status_code == 403
    kinds = [e["event_type"] for e in world.tech1.req("GET", f"/tickets/{tid}/events").json()]
    assert kinds == ["created", "assigned", "status_changed"]


def test_list_filters_and_pagination(world):
    for i in range(5):
        new_ticket(world.alice, title=f"Ticket {i}", priority="high" if i < 2 else "low")
    a = world.alice
    assert a.req("GET", "/tickets?limit=2").json()["total"] == 5
    assert len(a.req("GET", "/tickets?limit=2&offset=4").json()["items"]) == 1
    assert a.req("GET", "/tickets?priority=high").json()["total"] == 2
    assert a.req("GET", "/tickets?status=closed").json()["total"] == 0
    for bad in ("limit=0", "limit=101", "offset=-1", "status=nope", "priority=nope"):
        assert a.req("GET", f"/tickets?{bad}").status_code == 422, bad
    assert world.tech1.req("GET", "/tickets?assigned_to_me=true").json()["total"] == 0


def test_invalid_uuid_path(world):
    assert world.alice.req("GET", "/tickets/not-a-uuid").status_code == 422
