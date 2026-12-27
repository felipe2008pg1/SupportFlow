import logging
import threading
import time
import uuid
from collections import deque

import redis

logger = logging.getLogger("supportflow")


class MemoryLimiter:
    """In-memory sliding-window counter of failed attempts.

    Single-process only: used in development and tests. Production uses RedisBackend
    (see FailureLimiter) so every worker/replica shares the same counters.
    """

    _MAX_KEYS = 10_000

    def __init__(self, limit: int, window_seconds: int) -> None:
        self._limit = limit
        self._window = window_seconds
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._events.setdefault(key, deque())
        while q and now - q[0] > self._window:
            q.popleft()
        if not q:
            self._events.pop(key, None)
        return q

    def retry_after(self, key: str) -> int:
        """Seconds until the key is allowed again; 0 if not blocked."""
        now = time.monotonic()
        with self._lock:
            q = self._prune(key, now)
            if len(q) >= self._limit:
                return max(1, int(self._window - (now - q[0])) + 1)
            return 0

    def register_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._events) >= self._MAX_KEYS and key not in self._events:
                for k in list(self._events):
                    self._prune(k, now)
                if len(self._events) >= self._MAX_KEYS:
                    return  # fail open on memory pressure rather than crash
            self._events.setdefault(key, deque()).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


# Redis sliding window: a sorted set per key (member = unique id, score = Redis server time,
# so replicas with skewed clocks agree). Each script is one atomic step.
_RETRY_AFTER_LUA = """
local t = redis.call('TIME')
local now = tonumber(t[1]) + tonumber(t[2]) / 1000000
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - tonumber(ARGV[2]))
if redis.call('ZCARD', KEYS[1]) < tonumber(ARGV[1]) then return 0 end
local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
local wait = tonumber(ARGV[2]) - (now - tonumber(oldest[2]))
return math.max(1, math.floor(wait) + 1)
"""
_REGISTER_FAILURE_LUA = """
local t = redis.call('TIME')
local now = tonumber(t[1]) + tonumber(t[2]) / 1000000
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - tonumber(ARGV[1]))
redis.call('ZADD', KEYS[1], now, ARGV[2])
redis.call('ZREMRANGEBYRANK', KEYS[1], 0, -(tonumber(ARGV[3]) + 1))
redis.call('EXPIRE', KEYS[1], math.ceil(tonumber(ARGV[1])))
return 1
"""
# Per-key cap on stored events (bounds memory if one key is hammered); must stay >= any limit.
_MAX_EVENTS = 1000
# Seconds reported as Retry-After while the counter store is unreachable (fail closed).
_UNAVAILABLE_RETRY_AFTER = 30


class RedisBackend:
    """Sliding-window failure counters in Redis. Short timeouts: an outage must not hang requests."""

    def __init__(self, url: str, prefix: str = "sf:rl:") -> None:
        self._client = redis.Redis.from_url(
            url, socket_timeout=1.0, socket_connect_timeout=1.0, health_check_interval=30
        )
        self._prefix = prefix
        self._retry_after = self._client.register_script(_RETRY_AFTER_LUA)
        self._register_failure = self._client.register_script(_REGISTER_FAILURE_LUA)

    def _key(self, name: str, key: str) -> str:
        return f"{self._prefix}{name}:{key}"

    def retry_after(self, name: str, key: str, limit: int, window: int) -> int:
        return int(self._retry_after(keys=[self._key(name, key)], args=[limit, window]))

    def register_failure(self, name: str, key: str, window: int) -> None:
        self._register_failure(
            keys=[self._key(name, key)], args=[window, uuid.uuid4().hex, _MAX_EVENTS]
        )

    def reset(self, name: str, key: str) -> None:
        self._client.delete(self._key(name, key))

    def clear(self, name: str) -> None:
        """Drop every key of one limiter (tests only: SCAN is not meant for request paths)."""
        for k in self._client.scan_iter(match=f"{self._prefix}{name}:*", count=500):
            self._client.delete(k)

    def ping(self) -> bool:
        try:
            return bool(self._client.ping())
        except redis.RedisError:
            return False


_redis: RedisBackend | None = None


def configure(redis_url: str | None, *, prefix: str = "sf:rl:") -> None:
    """Select the counter store at start-up: Redis when a URL is given, else process memory."""
    global _redis
    _redis = RedisBackend(redis_url, prefix) if redis_url else None


def is_ready() -> bool:
    """False only when Redis is configured and unreachable (used by /health/ready)."""
    backend = _redis
    return backend is None or backend.ping()


def _log_unavailable(op: str, name: str, exc: Exception) -> None:
    # Class name only: connection errors can echo connection details.
    logger.error("ratelimit_backend_unavailable op=%s limiter=%s error=%s", op, name, type(exc).__name__)


class FailureLimiter:
    """Sliding-window counter of failed attempts, shared through Redis when configured.

    Redis unreachable => fails CLOSED: retry_after() reports a short block, because an
    attacker must not get unlimited guesses just because the counter store is down.
    Registering/resetting failures only logs (a successful login must not break on it).
    """

    def __init__(self, name: str, limit: int, window_seconds: int) -> None:
        if limit > _MAX_EVENTS:
            raise ValueError(f"limit must not exceed {_MAX_EVENTS}")
        self._name = name
        self._window = window_seconds
        self._limit = limit
        self._memory = MemoryLimiter(limit, window_seconds)

    def retry_after(self, key: str) -> int:
        """Seconds until the key is allowed again; 0 if not blocked."""
        backend = _redis
        if backend is None:
            return self._memory.retry_after(key)
        try:
            return backend.retry_after(self._name, key, self._limit, self._window)
        except redis.RedisError as exc:
            _log_unavailable("retry_after", self._name, exc)
            return _UNAVAILABLE_RETRY_AFTER

    def register_failure(self, key: str) -> None:
        backend = _redis
        if backend is None:
            self._memory.register_failure(key)
            return
        try:
            backend.register_failure(self._name, key, self._window)
        except redis.RedisError as exc:
            _log_unavailable("register_failure", self._name, exc)

    def reset(self, key: str) -> None:
        backend = _redis
        if backend is None:
            self._memory.reset(key)
            return
        try:
            backend.reset(self._name, key)
        except redis.RedisError as exc:
            _log_unavailable("reset", self._name, exc)

    def clear(self) -> None:
        """Tests only."""
        self._memory.clear()
        backend = _redis
        if backend is not None:
            backend.clear(self._name)


login_by_account = FailureLimiter("login_by_account", limit=5, window_seconds=900)
login_by_ip = FailureLimiter("login_by_ip", limit=30, window_seconds=900)
password_change = FailureLimiter("password_change", limit=5, window_seconds=900)
mfa_attempts = FailureLimiter("mfa_attempts", limit=5, window_seconds=900)
