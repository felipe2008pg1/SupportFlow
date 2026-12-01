"""Local dev helper: create all tables in the SQLite database from DATABASE_URL.

Migrations are PostgreSQL-only (see DECISIONS D12), so SQLite dev mode needs this.
Refuses to run against any other database.
"""

import sys

from app.db.base import Base
from app.db.session import engine
from app.models import mfa, refresh_token, ticket, user  # noqa: F401  (registers models)

if engine.dialect.name != "sqlite":
    sys.exit("dev_init.py only runs against SQLite; use `alembic upgrade head` for PostgreSQL.")

Base.metadata.create_all(engine)
print("Tables created.")