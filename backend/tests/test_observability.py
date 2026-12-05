import json
import logging
import re

import pytest

from app.core.logging_config import JsonFormatter, RequestIdFilter, log_safe, request_id_var
from app.db.session import get_db


def test_response_carries_generated_request_id(client):
    r = client.get("/health")
    assert re.fullmatch(r"[0-9a-f]{32}", r.headers["x-request-id"])
    assert client.get("/health").headers["x-request-id"] != r.headers["x-request-id"]


def test_well_formed_inbound_request_id_is_kept(client):
    r = client.get("/health", headers={"X-Request-ID": "proxy-abc_123.XYZ"})
    assert r.headers["x-request-id"] == "proxy-abc_123.XYZ"


@pytest.mark.parametrize("bad", ["short", "x" * 65, "has space in it", "inj<script>12345", "über-id-123456"])
def test_malformed_inbound_request_id_is_replaced(client, bad):
    try:
        r = client.get("/health", headers={"X-Request-ID": bad})
    except UnicodeEncodeError:  # client cannot even send non-latin-1 headers
        return
    assert r.headers["x-request-id"] != bad
    assert re.fullmatch(r"[0-9a-f]{32}", r.headers["x-request-id"])


def test_request_id_is_added_to_rejected_requests(client):
    r = client.get("/health", headers={"Host": "evil.example"})
    assert r.status_code == 400 and "x-request-id" in r.headers


def _record(message="hello", exc_info=None):
    rec = logging.LogRecord("supportflow.security", logging.WARNING, __file__, 1, message, (), exc_info)
    RequestIdFilter().filter(rec)
    return rec


def test_json_formatter_includes_request_id_and_escapes_newlines():
    token = request_id_var.set("req-12345678")
    try:
        line = JsonFormatter().format(_record("login_failed email=a@b.c\nFAKE LOG LINE"))
    finally:
        request_id_var.reset(token)
    assert "\n" not in line  # one record = one line: no log forging
    data = json.loads(line)
    assert data["request_id"] == "req-12345678" and data["level"] == "WARNING"
    assert data["message"] == "login_failed email=a@b.c\nFAKE LOG LINE"


def test_json_formatter_includes_stack_trace_only_in_logs():
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        data = json.loads(JsonFormatter().format(_record("failed", sys.exc_info())))
    assert "ValueError: boom" in data["exc"]


def test_readiness_ok(client):
    r = client.get("/health/ready")
    assert r.status_code == 200 and r.json() == {"status": "ready"}


def test_readiness_reports_unavailable_without_details(client):
    from sqlalchemy.exc import OperationalError

    class BrokenSession:
        def execute(self, *_a, **_k):
            raise OperationalError("SELECT 1", {}, Exception("password=secret host=db.internal"))

    # client.app, not a module-level import: test_health reloads app.main.
    client.app.dependency_overrides[get_db] = lambda: BrokenSession()
    r = client.get("/health/ready")
    assert r.status_code == 503 and r.json() == {"status": "unavailable"}
    assert "secret" not in r.text and "db.internal" not in r.text


@pytest.mark.parametrize(
    "raw,expected",
    [("plain", "plain"), ("a\nb", "a b"), ("a\r\nb", "a  b"), ("x\ry", "x y"), (True, "True"), (42, "42")],
)
def test_log_safe_neutralises_line_breaks(raw, expected):
    assert log_safe(raw) == expected