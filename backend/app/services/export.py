"""CSV export of tickets. Titles and descriptions are written by arbitrary requesters and are
opened by staff in spreadsheets, so every text cell is neutralised against formula injection."""

import csv
import io
from collections.abc import Iterable

from app.core.sla import aware
from app.models.ticket import Ticket

COLUMNS = (
    "id",
    "title",
    "status",
    "priority",
    "requester",
    "assignee",
    "created_at",
    "updated_at",
    "first_response_at",
    "resolved_at",
    "response_sla",
    "resolution_sla",
)

# Characters that make Excel/LibreOffice/Sheets evaluate a cell as a formula (CWE-1236).
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value: object) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


def _iso(value) -> str:
    return aware(value).isoformat() if value is not None else ""


def _enum(value) -> str:
    return getattr(value, "value", value)


def tickets_to_csv(tickets: Iterable[Ticket]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for t in tickets:
        sla = t.sla
        writer.writerow(
            [
                csv_safe(t.id),
                csv_safe(t.title),
                csv_safe(_enum(t.status)),
                csv_safe(_enum(t.priority)),
                csv_safe(t.requester.email),
                csv_safe(t.assignee.email if t.assignee else ""),
                _iso(t.created_at),
                _iso(t.updated_at),
                _iso(t.first_response_at),
                _iso(t.resolved_at),
                csv_safe(_enum(sla["response_status"])),
                csv_safe(_enum(sla["resolution_status"])),
            ]
        )
    return out.getvalue()