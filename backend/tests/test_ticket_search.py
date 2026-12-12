import uuid
from datetime import datetime, timezone

import pytest

from app.models.ticket import Ticket
from tests.test_tickets import new_ticket, world  # noqa: F401  (pytest fixture)


def titles(resp):
    assert resp.status_code == 200, resp.text
    return [t["title"] for t in resp.json()["items"]]


def search(actor, **params):
    return actor.req("GET", "/tickets", params=params)


def set_created_at(world, ticket_id, when):  # noqa: F811
    with world.client.session_factory() as db:
        db.get(Ticket, uuid.UUID(ticket_id)).created_at = when
        db.commit()


def test_search_matches_title_or_description_case_insensitively(world):  # noqa: F811
    new_ticket(world.alice, title="Printer on fire", description="smoke everywhere")
    new_ticket(world.alice, title="VPN down", description="cannot reach the PRINTER subnet")
    new_ticket(world.alice, title="Keyboard", description="sticky keys")
    assert sorted(titles(search(world.alice, q="printer"))) == ["Printer on fire", "VPN down"]
    assert titles(search(world.alice, q="SMOKE")) == ["Printer on fire"]
    assert titles(search(world.alice, q="  keyboard  ")) == ["Keyboard"]  # trimmed


def test_whitespace_only_query_is_ignored(world):  # noqa: F811
    new_ticket(world.alice, title="One")
    new_ticket(world.alice, title="Two")
    assert len(titles(search(world.alice, q="   "))) == 2


def test_like_wildcards_are_literal(world):  # noqa: F811
    new_ticket(world.alice, title="Disk 100% full", description="x")
    new_ticket(world.alice, title="Disk 1000 full", description="x")
    new_ticket(world.alice, title="snake_case name", description="x")
    new_ticket(world.alice, title="snakeXcase name", description="x")
    new_ticket(world.alice, title=r"path C:\temp", description="x")
    assert titles(search(world.alice, q="100%")) == ["Disk 100% full"]
    assert titles(search(world.alice, q="%")) == ["Disk 100% full"]  # not "match everything"
    assert titles(search(world.alice, q="snake_case")) == ["snake_case name"]
    assert titles(search(world.alice, q="_")) == ["snake_case name"]
    assert titles(search(world.alice, q="\\")) == [r"path C:\temp"]


def test_search_never_widens_visibility(world):  # noqa: F811
    new_ticket(world.alice, title="alice secret plan")
    new_ticket(world.bob, title="bob secret plan")
    assert titles(search(world.alice, q="secret")) == ["alice secret plan"]
    assert titles(search(world.bob, q="secret")) == ["bob secret plan"]
    # A requester cannot reach other people's tickets through the assignee filter either.
    assert titles(search(world.alice, assignee_id=world.tech1.id)) == []
    # Admin sees both.
    assert len(titles(search(world.admin, q="secret"))) == 2


def test_comments_and_internal_notes_are_not_searched(world):  # noqa: F811
    t = new_ticket(world.alice, title="Slow laptop")
    world.tech1.req("POST", f"/tickets/{t['id']}/assign", json={"assignee_id": world.tech1.id})
    world.tech1.req(
        "POST", f"/tickets/{t['id']}/comments", json={"body": "internal zebra finding", "internal": True}
    )
    assert titles(search(world.alice, q="zebra")) == []
    assert titles(search(world.tech1, q="zebra")) == []  # nobody searches comment text


def test_query_length_is_limited(world):  # noqa: F811
    assert search(world.alice, q="x" * 100).status_code == 200
    assert search(world.alice, q="x" * 101).status_code == 422


def test_assignee_and_unassigned_filters(world):  # noqa: F811
    a = new_ticket(world.alice, title="Assigned to t1")
    new_ticket(world.alice, title="Nobody yet")
    world.admin.req("POST", f"/tickets/{a['id']}/assign", json={"assignee_id": world.tech1.id})
    assert titles(search(world.admin, assignee_id=world.tech1.id)) == ["Assigned to t1"]
    assert titles(search(world.admin, unassigned=True)) == ["Nobody yet"]
    assert search(world.admin, unassigned=True, assignee_id=world.tech1.id).status_code == 422
    assert search(world.tech1, unassigned=True, assigned_to_me=True).status_code == 422
    assert search(world.admin, assignee_id="not-a-uuid").status_code == 422
    # Technicians only see their own or unassigned tickets, whatever they filter by.
    assert titles(search(world.tech2, assignee_id=world.tech1.id)) == []


def test_created_date_range_is_inclusive(world):  # noqa: F811
    old = new_ticket(world.alice, title="old")
    mid = new_ticket(world.alice, title="mid")
    new = new_ticket(world.alice, title="new")
    set_created_at(world, old["id"], datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc))
    set_created_at(world, mid["id"], datetime(2026, 1, 15, 23, 59, tzinfo=timezone.utc))
    set_created_at(world, new["id"], datetime(2026, 2, 1, 0, 0, tzinfo=timezone.utc))
    assert sorted(titles(search(world.alice, created_from="2026-01-02", created_to="2026-01-15"))) == ["mid"]
    assert sorted(titles(search(world.alice, created_from="2026-01-15"))) == ["mid", "new"]
    assert sorted(titles(search(world.alice, created_to="2026-01-01"))) == ["old"]
    assert search(world.alice, created_from="2026-03-01", created_to="2026-01-01").status_code == 422
    assert search(world.alice, created_from="31/12/2026").status_code == 422


def test_sort_by_priority_and_creation(world):  # noqa: F811
    new_ticket(world.alice, title="prio low", priority="low")
    new_ticket(world.alice, title="prio high", priority="high")
    new_ticket(world.tech1, title="prio critical", priority="critical")
    new_ticket(world.alice, title="prio medium", priority="medium")
    desc = titles(search(world.admin, q="prio", sort="priority", order="desc"))
    assert desc == ["prio critical", "prio high", "prio medium", "prio low"]
    asc = titles(search(world.admin, q="prio", sort="priority", order="asc"))
    assert asc == ["prio low", "prio medium", "prio high", "prio critical"]
    newest = titles(search(world.admin, q="prio"))  # default: newest first
    assert newest[0] == "prio medium" and newest[-1] == "prio low"
    oldest = titles(search(world.admin, q="prio", sort="created_at", order="asc"))
    assert oldest[0] == "prio low"
    assert len(titles(search(world.admin, q="prio", sort="updated_at"))) == 4


@pytest.mark.parametrize(
    "params",
    [{"sort": "title"}, {"sort": "id; DROP TABLE tickets"}, {"order": "sideways"}, {"sort": ""}],
)
def test_invalid_sort_is_rejected(world, params):  # noqa: F811
    assert search(world.admin, **params).status_code == 422


def test_total_and_pagination_respect_filters(world):  # noqa: F811
    for i in range(5):
        new_ticket(world.alice, title=f"match {i}")
    new_ticket(world.alice, title="other")
    page = search(world.alice, q="match", limit=2, offset=0).json()
    assert page["total"] == 5 and len(page["items"]) == 2
    last = search(world.alice, q="match", limit=2, offset=4).json()
    assert last["total"] == 5 and len(last["items"]) == 1
    seen = {t["id"] for off in (0, 2, 4) for t in search(world.alice, q="match", limit=2, offset=off).json()["items"]}
    assert len(seen) == 5  # stable ordering: no duplicates or gaps across pages


def test_existing_filters_still_combine_with_search(world):  # noqa: F811
    t = new_ticket(world.alice, title="combo one")
    new_ticket(world.alice, title="combo two", priority="high")
    world.tech1.req("POST", f"/tickets/{t['id']}/assign", json={"assignee_id": world.tech1.id})
    assert titles(search(world.alice, q="combo", priority="high")) == ["combo two"]
    assert titles(search(world.tech1, q="combo", assigned_to_me=True)) == ["combo one"]