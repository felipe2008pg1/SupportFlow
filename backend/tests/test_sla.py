import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.core.sla import POLICIES, aware
from app.models.ticket import Ticket, TicketPriority
from app.models.user import Role
from tests.test_tickets import Actor, new_ticket


@pytest.fixture()
def w(client):
    class W:
        pass

    o = W()
    o.client = client
    o.alice = Actor(client, "alice@example.com", Role.REQUESTER)
    o.tech = Actor(client, "tech@example.com", Role.TECHNICIAN)
    o.admin = Actor(client, "admin@example.com", Role.ADMIN)
    return o


def parse(s):
    return aware(datetime.fromisoformat(s))


def edit(client, tid, **fields):
    with client.session_factory() as db:
        t = db.get(Ticket, uuid.UUID(tid))
        for k, v in fields.items():
            setattr(t, k, v)
        db.commit()


def get(actor, tid):
    return actor.req("GET", f"/tickets/{tid}").json()


def now():
    return datetime.now(timezone.utc)


@pytest.mark.parametrize("prio", list(TicketPriority))
def test_due_dates_follow_policy(w, prio):
    t = new_ticket(w.tech, priority=prio.value)
    created = parse(t["created_at"])
    policy = POLICIES[prio]
    assert parse(t["sla"]["response_due_at"]) - created == policy.response
    assert parse(t["sla"]["resolution_due_at"]) - created == policy.resolution
    assert t["sla"]["response_status"] == "ok" and t["sla"]["resolution_status"] == "ok"
    assert t["first_response_at"] is None and t["sla"]["paused"] is False


def test_first_response_only_from_public_staff_reply(w):
    tid = new_ticket(w.alice)["id"]
    url = f"/tickets/{tid}/comments"
    w.alice.req("POST", url, json={"body": "any news?"})
    w.tech.req("POST", url, json={"body": "internal note", "internal": True})
    assert get(w.tech, tid)["first_response_at"] is None
    w.tech.req("POST", url, json={"body": "looking into it"})
    t = get(w.tech, tid)
    assert t["first_response_at"] is not None and t["sla"]["response_status"] == "met"
    first = t["first_response_at"]
    w.admin.req("POST", url, json={"body": "second reply"})
    assert get(w.tech, tid)["first_response_at"] == first  # never overwritten


def test_staff_replying_on_own_ticket_does_not_count(w):
    tid = new_ticket(w.tech)["id"]
    w.tech.req("POST", f"/tickets/{tid}/comments", json={"body": "note to self"})
    assert get(w.tech, tid)["first_response_at"] is None


def test_staff_status_change_counts_as_first_response(w):
    tid = new_ticket(w.alice)["id"]
    w.tech.req("POST", f"/tickets/{tid}/status", json={"status": "in_progress"})
    assert get(w.tech, tid)["first_response_at"] is not None


def test_requester_actions_do_not_count_as_response(w):
    tid = new_ticket(w.alice)["id"]
    w.alice.req("POST", f"/tickets/{tid}/status", json={"status": "closed"})
    t = get(w.alice, tid)
    assert t["first_response_at"] is None and t["sla"]["response_status"] == "not_applicable"
    assert t["sla"]["resolution_status"] == "not_applicable"


def test_breached_and_overdue_filter(w):
    ok_id = new_ticket(w.alice, title="fine ticket")["id"]
    late_id = new_ticket(w.alice, title="late ticket")["id"]
    past = now() - timedelta(minutes=5)
    edit(w.client, late_id, sla_response_due_at=past, sla_resolution_due_at=past)
    t = get(w.alice, late_id)
    assert t["sla"]["response_status"] == "breached" and t["sla"]["resolution_status"] == "breached"
    ids = [x["id"] for x in w.alice.req("GET", "/tickets?overdue=true").json()["items"]]
    assert ids == [late_id] and ok_id not in ids
    assert w.alice.req("GET", "/tickets?overdue=maybe").status_code == 422


def test_response_met_late_but_resolution_still_open(w):
    tid = new_ticket(w.alice)["id"]
    past = now() - timedelta(hours=2)
    edit(w.client, tid, sla_response_due_at=past, first_response_at=now())
    t = get(w.tech, tid)
    assert t["sla"]["response_status"] == "met_late"
    assert t["sla"]["resolution_status"] == "ok"
    assert w.tech.req("GET", "/tickets?overdue=true").json()["total"] == 0  # response already given


def test_at_risk_when_20_percent_window_left(w):
    tid = new_ticket(w.alice, priority="low")["id"]
    window = POLICIES[TicketPriority.LOW].resolution
    created = now() - window * 0.9  # 90% of the window already elapsed
    edit(w.client, tid, created_at=created, sla_resolution_due_at=created + window,
         sla_response_due_at=now() + timedelta(hours=5))
    assert get(w.alice, tid)["sla"]["resolution_status"] == "at_risk"
    created = now() - window * 0.5  # half elapsed: still fine
    edit(w.client, tid, created_at=created, sla_resolution_due_at=created + window)
    assert get(w.alice, tid)["sla"]["resolution_status"] == "ok"


def test_waiting_pauses_clock_and_resume_extends_due(w):
    tid = new_ticket(w.alice)["id"]
    base = get(w.tech, tid)
    base_due = parse(base["sla"]["resolution_due_at"])
    url = f"/tickets/{tid}/status"
    w.tech.req("POST", url, json={"status": "in_progress"})
    assert w.tech.req("POST", url, json={"status": "waiting"}).json()["sla"]["paused"] is True

    # While paused: never breached/overdue even with due dates in the past.
    past = now() - timedelta(hours=1)
    edit(w.client, tid, sla_resolution_due_at=past, sla_response_due_at=past,
         sla_paused_at=now() - timedelta(hours=1))
    t = get(w.tech, tid)
    assert t["sla"]["resolution_status"] == "paused"
    assert w.tech.req("GET", "/tickets?overdue=true").json()["total"] == 0

    t = w.tech.req("POST", url, json={"status": "in_progress"}).json()
    assert t["sla"]["paused"] is False
    extended = parse(t["sla"]["resolution_due_at"]) - base_due
    assert timedelta(minutes=59) < extended < timedelta(minutes=61)  # ~1h paused


def test_priority_change_recomputes_due_dates(w):
    t = new_ticket(w.alice)
    tid, created = t["id"], parse(t["created_at"])
    r = w.tech.req("PATCH", f"/tickets/{tid}", json={"priority": "critical"}).json()
    policy = POLICIES[TicketPriority.CRITICAL]
    assert parse(r["sla"]["resolution_due_at"]) - created == policy.resolution
    assert parse(r["sla"]["response_due_at"]) - created == policy.response


def test_resolution_met_and_met_late(w):
    tid = new_ticket(w.alice)["id"]
    url = f"/tickets/{tid}/status"
    w.tech.req("POST", url, json={"status": "in_progress"})
    assert w.tech.req("POST", url, json={"status": "resolved"}).json()["sla"]["resolution_status"] == "met"
    w.alice.req("POST", url, json={"status": "open"})  # reopen: clock resumes
    w.tech.req("POST", url, json={"status": "in_progress"})
    edit(w.client, tid, sla_resolution_due_at=now() - timedelta(minutes=1))
    assert get(w.tech, tid)["sla"]["resolution_status"] == "breached"
    assert w.tech.req("POST", url, json={"status": "resolved"}).json()["sla"]["resolution_status"] == "met_late"


def test_overdue_filter_respects_visibility(w):
    other = Actor(w.client, "bob@example.com", Role.REQUESTER)
    tid = new_ticket(w.alice)["id"]
    past = now() - timedelta(minutes=5)
    edit(w.client, tid, sla_response_due_at=past, sla_resolution_due_at=past)
    assert other.req("GET", "/tickets?overdue=true").json()["total"] == 0
    assert w.admin.req("GET", "/tickets?overdue=true").json()["total"] == 1
