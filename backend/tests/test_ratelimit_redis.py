import os
import time
import uuid

import pytest
import redis
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.core import ratelimit
from app.core.config import Settings

REDIS_URL = os.environ.get("TEST_REDIS_URL")
needs_redis = pytest.mark.skipif(not REDIS_URL, reason="TEST_REDIS_URL not set")
DEAD_REDIS_URL = "redis://127.0.0.1:1/0"  # nothing listens here: connection refused
LOGIN = {"email": "nobody@example.com", "password": "wrongwrongwrong"}


def delete_prefix(prefix: str) -> None:
    client = redis.Redis.from_url(REDIS_URL)
    for key in client.scan_iter(match=f"{prefix}*"):
        client.delete(key)


@pytest.fixture()
def redis_limiter():
    """Use Redis for the module-level limiters in a namespace unique to this test."""
    prefix = f"test:{uuid.uuid4().hex}:"
    ratelimit.configure(REDIS_URL, prefix=prefix)
    try:
        yield
    finally:
        ratelimit.configure(None)
        delete_prefix(prefix)


@pytest.fixture()
def dead_redis():
    ratelimit.configure(DEAD_REDIS_URL)
    try:
        yield
    finally:
        ratelimit.configure(None)


# --- behaviour against a real Redis (CI postgres job) -----------------------------------


@needs_redis
def test_blocks_at_the_limit_and_reset_clears(redis_limiter):
    limiter = ratelimit.FailureLimiter("t_block", limit=3, window_seconds=60)
    for _ in range(2):
        limiter.register_failure("k")
    assert limiter.retry_after("k") == 0
    limiter.register_failure("k")
    assert 1 <= limiter.retry_after("k") <= 61
    assert limiter.retry_after("other") == 0
    limiter.reset("k")
    assert limiter.retry_after("k") == 0


@needs_redis
def test_failures_expire_after_the_window(redis_limiter):
    limiter = ratelimit.FailureLimiter("t_expiry", limit=1, window_seconds=1)
    limiter.register_failure("k")
    assert limiter.retry_after("k") >= 1
    time.sleep(1.5)
    assert limiter.retry_after("k") == 0


@needs_redis
def test_state_is_shared_between_backends():
    """Two backend objects on one Redis behave like two API replicas."""
    prefix = f"test:{uuid.uuid4().hex}:"
    a = ratelimit.RedisBackend(REDIS_URL, prefix)
    b = ratelimit.RedisBackend(REDIS_URL, prefix)
    try:
        for _ in range(3):
            a.register_failure("t_shared", "k", 60)
        assert b.retry_after("t_shared", "k", 3, 60) >= 1
        assert b.retry_after("t_shared", "k", 4, 60) == 0
        b.reset("t_shared", "k")
        assert a.retry_after("t_shared", "k", 3, 60) == 0
    finally:
        delete_prefix(prefix)


@needs_redis
def test_stored_events_per_key_are_capped():
    prefix = f"test:{uuid.uuid4().hex}:"
    backend = ratelimit.RedisBackend(REDIS_URL, prefix)
    try:
        for _ in range(ratelimit._MAX_EVENTS + 5):
            backend.register_failure("t_cap", "k", 60)
        size = redis.Redis.from_url(REDIS_URL).zcard(f"{prefix}t_cap:k")
        assert size == ratelimit._MAX_EVENTS
    finally:
        delete_prefix(prefix)


@needs_redis
def test_login_lockout_is_enforced_through_redis(client, redis_limiter):
    for _ in range(5):
        assert client.post("/auth/login", json=LOGIN).status_code == 401
    blocked = client.post("/auth/login", json=LOGIN)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1


# --- Redis unreachable: no server needed -------------------------------------------------


def test_unreachable_redis_fails_closed(dead_redis):
    limiter = ratelimit.FailureLimiter("t_dead", limit=5, window_seconds=60)
    assert limiter.retry_after("k") == ratelimit._UNAVAILABLE_RETRY_AFTER


def test_unreachable_redis_does_not_break_register_or_reset(dead_redis):
    limiter = ratelimit.FailureLimiter("t_dead", limit=5, window_seconds=60)
    limiter.register_failure("k")
    limiter.reset("k")


def test_login_is_refused_while_redis_is_down(client, dead_redis):
    r = client.post("/auth/login", json=LOGIN)
    assert r.status_code == 429
    assert r.headers["Retry-After"] == str(ratelimit._UNAVAILABLE_RETRY_AFTER)


def test_readiness_is_unavailable_while_redis_is_down(client, dead_redis):
    assert client.get("/health/ready").status_code == 503


# --- Settings ---------------------------------------------------------------------------


def production_settings(monkeypatch, redis_url=None):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    if redis_url is None:
        monkeypatch.delenv("REDIS_URL", raising=False)
    else:
        monkeypatch.setenv("REDIS_URL", redis_url)
    return Settings(_env_file=None)


def test_production_requires_redis_url(monkeypatch):
    with pytest.raises(ValidationError):
        production_settings(monkeypatch)


def test_production_requires_a_redis_password(monkeypatch):
    with pytest.raises(ValidationError):
        production_settings(monkeypatch, "redis://redis:6379/0")


def test_production_accepts_redis_url_with_password(monkeypatch):
    s = production_settings(monkeypatch, "redis://:s3cret@redis:6379/0")
    assert s.redis_url.endswith("@redis:6379/0")


@pytest.mark.parametrize(
    "value", ["http://redis:6379", "redis://", "redis:6379", "redis://host:notaport/0"]
)
def test_redis_url_must_be_a_redis_url(monkeypatch, value):
    monkeypatch.setenv("REDIS_URL", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_development_may_omit_redis(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert Settings(_env_file=None).redis_url == ""