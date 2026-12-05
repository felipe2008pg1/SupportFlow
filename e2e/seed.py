"""Seed the throw-away SQLite database used by the browser tests.

Run from the backend directory (see playwright.config.mjs). It refuses to touch anything
that is not an `e2e` SQLite file, wipes it, creates the schema, and writes the generated
secrets/recovery codes to e2e/.seed.json for the tests to read.
"""

import json
import os
import sys
from pathlib import Path

URL = os.environ.get("DATABASE_URL", "")
if not URL.startswith("sqlite:///") or "e2e" not in URL:
    sys.exit("seed.py only runs against an e2e SQLite database (DATABASE_URL=sqlite:///./e2e.db)")

db_file = Path(URL.removeprefix("sqlite:///"))
db_file.unlink(missing_ok=True)

# The app package lives in ../backend (this script is started from there but sits in e2e/).
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core import crypto, totp  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.models import mfa, refresh_token, ticket, user  # noqa: E402,F401  (registers models)
from app.models.mfa import MfaRecoveryCode  # noqa: E402
from app.models.user import Role, User  # noqa: E402
from app.services.mfa import _hash_recovery, _new_recovery_code, _normalize  # noqa: E402

PASSWORD = "E2e-password-12345"  # noqa: S105  (throw-away credential of the e2e-only database)

Base.metadata.create_all(engine)

out: dict = {"password": PASSWORD, "users": {}}


def add(db, key: str, email: str, role: Role, mfa_enabled: bool) -> None:
    entry: dict = {"email": email}
    account = User(email=email, hashed_password=hash_password(PASSWORD), role=role)
    if mfa_enabled:
        secret = totp.generate_secret()
        account.mfa_enabled = True
        account.mfa_secret_enc = crypto.encrypt(secret)
        entry["secret"] = secret
    db.add(account)
    db.flush()
    if mfa_enabled:
        codes = [_new_recovery_code() for _ in range(10)]
        db.add_all(
            MfaRecoveryCode(user_id=account.id, code_hash=_hash_recovery(_normalize(c))) for c in codes
        )
        entry["recovery"] = codes
    out["users"][key] = entry


with SessionLocal() as db:
    add(db, "requester", "requester@example.com", Role.REQUESTER, mfa_enabled=False)
    add(db, "tech", "tech@example.com", Role.TECHNICIAN, mfa_enabled=True)
    add(db, "admin", "admin@example.com", Role.ADMIN, mfa_enabled=True)
    add(db, "newtech", "newtech@example.com", Role.TECHNICIAN, mfa_enabled=False)  # must enrol at login
    db.commit()

Path(__file__).with_name(".seed.json").write_text(json.dumps(out, indent=2))
print("e2e database seeded")