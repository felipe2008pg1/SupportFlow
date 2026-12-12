import csv
import io
import logging

import pytest

from app.services import export as export_service
from app.services import tickets as tickets_service
from tests.test_tickets import new_ticket, world  # noqa: F401  (pytest fixture)


def parse(resp):
    assert resp.status_code == 200, resp.text
    text = resp.content.decode("utf-8")
    assert text.startswith("\ufeff")  # BOM so Excel detects UTF-8
    return list(csv.reader(io.StringIO(text.removeprefix("\ufeff"))))


def export(actor, **params):
    return actor.req("GET", "/tickets/export.csv", params=params)


def test_export_requires_authentication_and_staff_role(world):  # noqa: F811
    assert world.client.get("/tickets/export.csv").status_code == 401
    assert export(world.alice).status_code == 403
    assert export(world.tech1).status_code == 200
    assert export(world.admin).status_code == 200


def test_export_response_headers_and_columns(world):  # noqa: F811
    new_ticket(world.alice, title="Café ☕ résumé", description="ünïcode")
    r = export(world.admin)
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"].startswith('attachment; filename="tickets-')
    assert r.headers["content-disposition"].endswith('.csv"')
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-total-count"] == "1" and r.headers["x-export-truncated"] == "false"
    rows = parse(r)
    assert tuple(rows[0]) == export_service.COLUMNS
    row = dict(zip(rows[0], rows[1], strict=True))
    assert row["title"] == "Café ☕ résumé" and row["requester"] == "alice@example.com"
    assert row["status"] == "open" and row["assignee"] == "" and row["resolved_at"] == ""
    assert row["created_at"].endswith("+00:00") and row["response_sla"] and row["resolution_sla"]


@pytest.mark.parametrize(
    "title",
    ['=HYPERLINK("http://evil.example","click")', "+1+1", "-2+3", "@SUM(A1:A9)"],
)
def test_formula_injection_is_neutralised(world, title):  # noqa: F811
    new_ticket(world.alice, title=title)
    rows = parse(export(world.admin))
    cell = dict(zip(rows[0], rows[1], strict=True))["title"]
    assert cell.startswith("'") and not cell.startswith("''")
    assert cell[1:] == title


def test_csv_safe_unit():
    assert export_service.csv_safe("=1+1") == "'=1+1"
    assert export_service.csv_safe("+x") == "'+x"
    assert export_service.csv_safe("-x") == "'-x"
    assert export_service.csv_safe("@x") == "'@x"
    assert export_service.csv_safe("\r=x") == "'\r=x"
    assert export_service.csv_safe("\t=x") == "'\t=x"
    assert export_service.csv_safe("normal = text") == "normal = text"
    assert export_service.csv_safe("") == "" and export_service.csv_safe(None) == ""
    assert export_service.csv_safe(42) == "42"


def test_export_honours_filters_and_visibility(world):  # noqa: F811
    mine = new_ticket(world.alice, title="export mine", priority="high")
    new_ticket(world.alice, title="export unassigned")
    other = new_ticket(world.bob, title="export theirs")
    world.admin.req("POST", f"/tickets/{mine['id']}/assign", json={"assignee_id": world.tech1.id})
    world.admin.req("POST", f"/tickets/{other['id']}/assign", json={"assignee_id": world.tech2.id})

    def titles_of(resp):
        rows = parse(resp)
        return sorted(r[1] for r in rows[1:])

    assert titles_of(export(world.admin, q="export")) == ["export mine", "export theirs", "export unassigned"]
    assert titles_of(export(world.admin, priority="high")) == ["export mine"]
    # tech1 sees their own ticket and the unassigned one, never tech2's.
    assert titles_of(export(world.tech1, q="export")) == ["export mine", "export unassigned"]
    assert export(world.admin, sort="nope").status_code == 422
    assert export(world.admin, unassigned=True, assignee_id=world.tech1.id).status_code == 422


def test_export_is_capped_and_reports_truncation(world, monkeypatch):  # noqa: F811
    for i in range(3):
        new_ticket(world.alice, title=f"bulk {i}")
    monkeypatch.setattr(tickets_service, "EXPORT_MAX_ROWS", 2)
    r = export(world.admin)
    assert len(parse(r)) == 3  # header + 2 rows
    assert r.headers["x-total-count"] == "3" and r.headers["x-export-truncated"] == "true"


def test_export_is_audited(world, caplog):  # noqa: F811
    new_ticket(world.alice, title="audited")
    with caplog.at_level(logging.INFO, logger="supportflow.security"):
        export(world.admin)
    assert any("tickets_exported" in m and world.admin.id in m for m in caplog.messages)


def test_export_route_is_not_shadowed_by_ticket_id(world):  # noqa: F811
    # A ticket id lookup of "export.csv" would be a 422 (bad UUID); the export route wins.
    assert export(world.admin).status_code == 200
    assert world.admin.req("GET", "/tickets/not-a-uuid").status_code == 422