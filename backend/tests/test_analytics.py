import uuid
from datetime import timedelta

import pytest

from app.core.sla import aware
from app.models.ticket import Ticket
from app.models.user import Role
from tests.test_sla import edit, now
from tests.test_tickets import Actor, new_ticket

URL = "/analytics/summary"


@pytest.fixture()
def w(client):
    class W:
        pass

    o = W()
    o.client = client
    o.alice = Actor(client, "alice@example.com", Role.REQUESTER)
    o.tech = Actor(client, "tech@example.com", Role.TECHNICIAN)
    o.tech2 = Actor(client, "tech2@example.com", Role.TECHNICIAN)
    o.admin = Actor(client, "admin@example.com", Role.ADMIN)
    return o


def created_at(client, tid):
    with client.session_factory() as db:
        return aware(db.get(Ticket, uuid.UUID(tid)).created_at)


def test_access_control_and_validation(w):
    assert w.client.get(URL).status_code == 401
    assert w.alice.req("GET", URL).status_code == 403
    for bad in ("days=0", "days=366", "days=abc"):
        assert w.admin.req("GET", f"{URL}?{bad}").status_code == 422, bad
    assert w.admin.req("GET", f"{URL}?days=365").status_code == 200


def test_empty_dataset(w):
    r = w.admin.req("GET", f"{URL}?days=7")
    d = r.json()
    assert r.headers["cache-control"] == "no-store"
    assert d["totals"] == {"created": 0, "resolved": 0, "open_now": 0}
    assert d["sla"]["response"]["compliance_rate"] is None
    assert d["avg_first_response_seconds"] is None and d["avg_resolution_seconds"] is None
    assert d["workload"] == [] and sum(x["count"] for x in d["daily_created"]) == 0
    assert len(d["daily_created"]) == 8  # days + 1 calendar days, zero-filled
    assert set(d["by_status"]) == {"open", "in_progress", "waiting", "resolved", "closed"}
    assert set(d["by_priority"]) == {"low", "medium", "high", "critical"}


def test_populated_counts_sla_and_workload(w):
    t1 = new_ticket(w.alice, title="first one", priority="medium")["id"]
    t2 = new_ticket(w.alice, title="second one", priority="high")["id"]
    t3 = new_ticket(w.alice, title="third one", priority="low")["id"]
    w.tech.req("POST", f"/tickets/{t1}/comments", json={"body": "on it"})  # response met
    past = now() - timedelta(hours=3)
    edit(w.client, t2, sla_response_due_at=past, first_response_at=now())  # met late
    edit(w.client, t3, sla_response_due_at=past, sla_resolution_due_at=past)  # breached
    w.admin.req("POST", f"/tickets/{t1}/assign", json={"assignee_id": w.tech.id})

    d = w.admin.req("GET", URL).json()
    assert d["totals"] == {"created": 3, "resolved": 0, "open_now": 3}
    assert d["by_status"]["open"] == 3
    assert d["by_priority"] == {"low": 1, "medium": 1, "high": 1, "critical": 0}
    assert d["sla"]["response"] == {"met": 1, "met_late": 1, "breached": 1, "compliance_rate": 0.3333}
    assert d["sla"]["resolution"] == {"met": 0, "met_late": 0, "breached": 1, "compliance_rate": 0.0}
    load = {(i["assignee"] or {}).get("email"): i["open_tickets"] for i in d["workload"]}
    assert load == {"tech@example.com": 1, None: 2}
    assert d["daily_created"][-1]["count"] == 3 and sum(x["count"] for x in d["daily_created"]) == 3


def test_averages_and_resolved_totals(w):
    t1 = new_ticket(w.alice, title="avg one")["id"]
    t2 = new_ticket(w.alice, title="avg two")["id"]
    c1, c2 = created_at(w.client, t1), created_at(w.client, t2)
    edit(w.client, t1, first_response_at=c1 + timedelta(seconds=600))
    edit(w.client, t2, first_response_at=c2 + timedelta(seconds=1200),
         status="resolved", resolved_at=c2 + timedelta(seconds=3600))
    d = w.admin.req("GET", URL).json()
    assert d["avg_first_response_seconds"] == pytest.approx(900, abs=1)
    assert d["avg_resolution_seconds"] == pytest.approx(3600, abs=1)
    assert d["totals"]["resolved"] == 1 and d["totals"]["open_now"] == 1
    assert d["sla"]["resolution"]["met"] == 1


def test_period_filters_created_but_not_backlog(w):
    old = new_ticket(w.alice, title="old ticket")["id"]
    new_ticket(w.alice, title="new ticket")
    edit(w.client, old, created_at=now() - timedelta(days=40))
    d = w.admin.req("GET", f"{URL}?days=30").json()
    assert d["totals"]["created"] == 1  # only the recent one
    assert d["by_status"]["open"] == 2  # backlog snapshot includes the old one
    assert d["totals"]["open_now"] == 2
    assert w.admin.req("GET", f"{URL}?days=90").json()["totals"]["created"] == 2


def test_technician_scope_matches_ticket_visibility(w):
    mine = new_ticket(w.alice, title="mine ticket")["id"]
    theirs = new_ticket(w.alice, title="theirs ticket")["id"]
    new_ticket(w.alice, title="unassigned one")
    w.admin.req("POST", f"/tickets/{mine}/assign", json={"assignee_id": w.tech.id})
    w.admin.req("POST", f"/tickets/{theirs}/assign", json={"assignee_id": w.tech2.id})
    assert w.tech.req("GET", URL).json()["totals"]["created"] == 2  # mine + unassigned
    assert w.tech2.req("GET", URL).json()["totals"]["created"] == 2
    assert w.admin.req("GET", URL).json()["totals"]["created"] == 3
    emails = {(i["assignee"] or {}).get("email") for i in w.tech.req("GET", URL).json()["workload"]}
    assert "tech2@example.com" not in emails


def test_no_sensitive_fields_leak(w):
    new_ticket(w.alice)
    text = w.admin.req("GET", URL).text
    assert "hashed_password" not in text and "description" not in text
