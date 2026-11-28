import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import app

ORIGIN = "http://localhost:8080"


@pytest.fixture()
def api():
    with TestClient(app, base_url="http://localhost") as c:
        yield c


def preflight(api, method, origin=ORIGIN):
    return api.options(
        "/tickets",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )


@pytest.mark.parametrize("method", ["GET", "POST", "PATCH"])
def test_cors_allows_methods_the_frontend_uses(api, method):
    r = preflight(api, method)
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == ORIGIN
    assert r.headers["access-control-allow-credentials"] == "true"
    assert method in r.headers["access-control-allow-methods"]


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_cors_rejects_unused_methods(api, method):
    assert preflight(api, method).status_code == 400


def test_cors_rejects_foreign_origin(api):
    r = preflight(api, "POST", origin="http://evil.example")
    assert r.status_code == 400 and "access-control-allow-origin" not in r.headers


def test_host_header_allow_list(api):
    assert api.get("/health").status_code == 200
    assert api.get("/health", headers={"Host": "evil.example"}).status_code == 400
    assert api.get("/health", headers={"Host": "localhost:8000"}).status_code == 200


def test_oversized_body_rejected_before_processing(api):
    r = api.post("/auth/login", content=b"x" * (1_048_576 + 1), headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json() == {"detail": "Request body too large"}


def test_chunked_body_requires_length(api):
    def chunks():
        yield b'{"email": "a@b.co",'
        yield b'"password": "x"}'

    r = api.post("/auth/login", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 411


def test_normal_body_still_accepted(api):
    r = api.post("/auth/login", json={"email": "not-an-email", "password": "x"})
    assert r.status_code == 422  # reached request validation, i.e. not blocked by the size guard


def test_api_responses_are_not_cacheable(api):
    r = api.get("/health")
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_production_refuses_debug_mode(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DEBUG", "true")
    with pytest.raises(ValidationError):
        Settings()


def test_secret_key_placeholder_and_short_values_rejected(monkeypatch):
    for bad in ("CHANGE_ME" + "x" * 30, "short"):
        monkeypatch.setenv("SECRET_KEY", bad)
        with pytest.raises(ValidationError):
            Settings()
