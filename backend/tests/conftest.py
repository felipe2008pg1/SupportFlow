import os

# conftest.py is imported by pytest before test modules are collected, so
# these env vars are guaranteed to be set before `app.main` (and its
# lru_cache'd Settings) get imported anywhere in the test suite. This keeps
# Settings consistent across all test modules instead of depending on
# import order.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost:5432/test")
os.environ.setdefault("SECRET_KEY", "test-secret-key-0123456789-abcdefghijkl")
os.environ.setdefault("ALLOWED_ORIGINS", "http://localhost:8080")
os.environ.setdefault("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
# Behaviour-changing settings are forced (not setdefault) so tests never inherit the
# developer's shell or backend/.env (e.g. MFA_REQUIRED_FOR_STAFF=true from manual testing).
os.environ["ENVIRONMENT"] = "development"
os.environ["MFA_REQUIRED_FOR_STAFF"] = "false"

import pytest  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.db.base import Base  # noqa: E402
from app.models.mfa import MfaRecoveryCode  # noqa: E402,F401
from app.models.refresh_token import RefreshToken  # noqa: E402,F401
from app.models.ticket import Ticket, TicketComment, TicketEvent  # noqa: E402,F401
from app.models.user import User  # noqa: E402,F401


def _make_engine():
    """In-memory SQLite by default; a real PostgreSQL when TEST_DATABASE_URL is set (CI).

    The PostgreSQL schema is dropped and recreated around every test, so the target
    database name must contain "test" to make wiping a real database impossible.
    """
    from sqlalchemy.pool import StaticPool

    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url:
        return create_engine(
            "sqlite://",
            future=True,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    if "test" not in (make_url(url).database or ""):
        pytest.exit("TEST_DATABASE_URL must point to a database whose name contains 'test'", 2)
    return create_engine(url, future=True)


@pytest.fixture()
def test_engine():
    engine = _make_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def db_session(test_engine):
    session = sessionmaker(bind=test_engine, future=True)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(test_engine):
    from fastapi.testclient import TestClient

    from app.core import ratelimit
    from app.db.session import get_db
    from app.main import app

    Session = sessionmaker(bind=test_engine, future=True)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    ratelimit.login_by_account.clear()
    ratelimit.login_by_ip.clear()
    ratelimit.password_change.clear()
    ratelimit.mfa_attempts.clear()
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, base_url="http://localhost") as c:
        c.session_factory = Session
        yield c
    app.dependency_overrides.clear()