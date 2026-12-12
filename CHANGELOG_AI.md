# CHANGELOG_AI.md

## Session 1 — 2026-10-28 → 2026-11-27 (greenfield build on top of the original scaffold)

### Implemented
1. Alembic setup + `Role` on users (migration 0001).
2. JWT auth: login/refresh/logout, rotating refresh tokens with reuse detection, `/users/me`, CLI `create-admin` (0002).
3. Tickets: CRUD-ish API, comments (internal notes), assignment, priority, state machine, audit events (0003).
4. User management (admin): create/list/get/patch/reset-password, own password change, last-admin and self-modification guards.
5. SLA (migration 0004): due dates, pause on `waiting`, first-response tracking, `?overdue=true`.
6. Analytics (`GET /analytics/summary`).
7. Frontend (vanilla JS): login/session restore, ticket list/create/detail, users, account, analytics.
8. Hardening: Host allow-list, 1 MiB body limit, global `no-store`, CORS `PATCH`, CSP `form-action`; CI workflow, Dependabot, SECURITY.md, README.md.
9. Docs for AI continuity: CLAUDE.md, ARCHITECTURE.md, TODO.md, DECISIONS.md, this file.

### Changed (original scaffold)
- `requirements.txt`: added missing `fastapi`, `uvicorn[standard]`, `PyJWT`, `pydantic[email]`.
- `docker-compose.yml`: ports bound to `127.0.0.1` (api 8000, web 8080). `frontend/Dockerfile`+`nginx.conf`: `nginx-unprivileged`, port 8080. `backend/Dockerfile`: copies `alembic.ini` + `migrations`.
- `Settings` gained `secret_key`, token lifetimes, `allowed_hosts`, `cookie_secure`; `app/models/user.py` gained `role`.
- `app/services/tickets.py` errors now inherit `ServiceError` (`services/errors.py`).

### Fixed
- Missing runtime deps (container could not start). CORS lacked `PATCH` (frontend PATCH calls would fail in browsers; tests did not catch it because TestClient/Node fetch ignore CORS).
- Assistant-supplied PowerShell snippet generated a 16-char `SECRET_KEY` (`Get-Random -Count 64` over 16 hex chars) → app refused to start; replaced by `RandomNumberGenerator`.
- Test-only: SLA at-risk test and a couple of status-code expectations corrected (code was right).

### Files/components affected
Everything under `backend/app` (new: api/, services/, schemas/, core/{tokens,ratelimit,sla}.py, models/{refresh_token,ticket}.py, cli.py), `backend/migrations/` (0001–0004), `backend/tests/` (104 tests), `frontend/` (all JS/CSS/HTML new), `.github/`, `SECURITY.md`, `README.md`, `setup.ps1`.

### Technical decisions
See `DECISIONS.md` (D1–D14).

### Problems encountered
- **README incident:** the assistant's zip overwrote the user's `README.md`; it was committed/pushed in `d36bd70`. Original is commit `9835b0d`. Restore was instructed (`git checkout 9835b0d -- README.md`, commit, push); **not confirmed**.
- User-environment friction: Docker daemon not running; no admin rights on second PC (Docker not installable → SQLite dev mode, README/docs describe it); files created in wrong folders / unsaved; commands pasted with literal placeholders or several at once; stale zip (`frontend-pronto.zip` vs `(1)`) extracted.
- Assistant sandbox reset several times (uncommitted work lost once: step 8 analytics rewritten from scratch). Only zips in `/mnt/user-data/outputs` survived — the user's repo is the source of truth.
- PostgreSQL paths verified only manually (local PG 16 in sandbox); frontend e2e (jsdom) run ad hoc, not saved in repo.
- CI workflow never observed running on GitHub.

### Unfinished
All items in `TODO.md` P0–P2. No known failing tests (104 pass, ruff + bandit clean, pip-audit clean at time of writing).

### Recommended next step
P0 verification (README restored? CI green? browser test of PATCH flows), then **TOTP MFA** for technicians/admins (migration `0005`).

## Session 2 — 2026-11-29 (TOTP MFA)

### Implemented
- **TOTP MFA (optional per user).** Migration `0005` (`users.mfa_enabled/mfa_secret_enc/mfa_last_step`, table `mfa_recovery_codes`).
- `core/totp.py` (RFC 6238, stdlib only, ±1 step drift, constant-time compare, RFC vectors tested), `core/crypto.py` (Fernet; key = `MFA_ENCRYPTION_KEY` or HKDF-derived from `SECRET_KEY`), `core/tokens.py` (`typ=mfa` challenge JWT, 5 min).
- `services/mfa.py`, `api/mfa.py`, `schemas/mfa.py`: `GET /users/me/mfa`, `POST /users/me/mfa/{setup,enable,disable,recovery-codes}`, admin `POST /users/{id}/mfa/reset`.
- Login step-up: `POST /auth/login` returns `{mfa_required, mfa_token}` (no cookie/session) for MFA accounts; `POST /auth/login/mfa` finishes login. `UserOut.mfa_enabled`.
- CLI `python -m app.cli reset-mfa <email>` (last-resort recovery).
- Frontend: login second step, account MFA card (enrol/confirm/recovery codes/disable), admin "Remover MFA" + MFA column.
- Tests: 34 new (`test_totp.py`, `test_mfa.py`) → 138 total. ruff, bandit, pip-audit clean.

### Changed
- `Settings`: `MFA_ENCRYPTION_KEY` (required in production, must be a valid Fernet key), `MFA_ISSUER`. `.env.example` updated. `requirements.txt`: `cryptography==50.0.2`.
- `api.login()` in the frontend now resolves to `{user}` or `{mfaToken}`.
- `test_health.py` production test now sets `MFA_ENCRYPTION_KEY`.

### Verified (P0)
- README.md on `main` is identical to `9835b0d` (user's original). CI status not checked (GitHub API rate-limited); Migration `0005` verified on PostgreSQL 16 (sandbox, no Docker): upgrade/downgrade/upgrade OK, `alembic check` shows no model drift; full MFA flow (enable, login, TOTP replay, recovery code reuse, disable) smoke-tested against real PG. User confirmed the patch was pushed.

### Unfinished / next
MFA is optional, not enforced for staff (see `TODO.md` P1). No QR code (manual key entry). Browser test of MFA screens not done.

## Session 2b — 2026-11-29 (MFA enforced for staff)

### Implemented
- `MFA_REQUIRED_FOR_STAFF` (empty = on in production, off otherwise; `Settings.staff_mfa_enforced`). Technicians/admins without MFA get `{mfa_enrollment_required, enrollment_token}` (JWT `typ=mfa_enroll`, 10 min) from `/auth/login` and **no session**.
- `POST /auth/mfa-enrollment/setup` and `/enable` (token-authenticated); `enable` confirms the first code, returns recovery codes **and opens the session** (cookie + access token).
- `rotate_session` refuses unenrolled staff when policy applies (policy turned on / role promoted after login); `disable` is 403 for roles that require MFA; `GET /users/me/mfa` gained `required`.
- Frontend: forced-enrolment screen on login (secret, code, recovery codes), MFA card hides "Desativar" when required.
- Tests: `test_mfa_enforcement.py` (13) → 152 total; ruff, bandit, pip-audit clean.
- Fixed test pollution in `test_health.py` (production Settings stayed cached for later tests; now `monkeypatch.undo()` before rebuilding).

### Changed
- `api.login()` may also resolve `{enrollmentToken}`. `MfaStatus` response has `required`.

## Session 2c — 2026-11-29 (delivery, repo sync, docs)

### Done
- Patches delivered via `git am`; user's old clone was stale (behind `origin/main`, untracked session-1 files) → fresh clone `SupportFlow-new` is now the working clone. Commits on the user's side: `88bcd88` (MFA), `3853ede` (docs: PG verification), `be2d036` (user's English translation of `SECURITY.md`), `2a027fb` (staff MFA enforcement, applied with `--exclude=SECURITY.md`), `d6ceddf` (SECURITY.md: two MFA lines updated). **Push of `be2d036`..`d6ceddf` + this docs commit pending at the time of writing** (user was asked for the log output first).
- Docs refreshed: `CLAUDE.md` (language rule, patch workflow, environment, git pitfalls, current state), `TODO.md`, `DECISIONS.md` (D20), this file.

### Problems encountered
- `git am` failed three times for environmental reasons (wrong/stale clone; stray `.git/rebase-apply`; `SECURITY.md` locally modified = user's English translation). Lesson recorded in `CLAUDE.md`: check `git status`/`git log` of the user's clone before sending patches; exclude files the user edits.
- Test pollution found and fixed in `tests/test_health.py` (cached production `Settings`).

### Unfinished
`TODO.md` P0 (CI result, browser tests) and P1 (UI language question, MFA browser test).

## Session 3 — 2026-12-03

- UI translated to English (161 string replacements, `toLocaleString("en-US")`, `<html lang="en">`); D20.
- CI: `postgres` job (migrate up, last migration reversible, `alembic check`); `bandit`/`pip-audit` pinned in `requirements-dev.txt`; `.gitattributes` (`eol=lf`); `*.db` ignored.
- Incident: `backend/dev.db` (SQLite dev DB with a test admin) was committed in `6467acd` by `git add -A` and published; untracked in `f220d98`. It remains in history (test data only).
- MFA QR code: `segno==1.6.6`, `core/qr.py`, `qr_rows` in both setup responses, `frontend/js/qr.js`. Verified end to end with a real decoder (zxing). 154 tests; ruff, bandit, pip-audit clean.
- Dependabot bumps (alembic 1.20.1, pydantic 2.14.4, sqlalchemy 2.1.9) tested together: suite + PG migrations OK.
- Tests now run on PostgreSQL in CI: `conftest.py` builds the engine from `TEST_DATABASE_URL` (SQLite in-memory when unset; DB name must contain "test"; schema dropped/recreated per test). 154 tests pass on SQLite and on PostgreSQL 16. Conftest also forces `ENVIRONMENT=development` and `MFA_REQUIRED_FOR_STAFF=false` so local shell variables cannot change test behaviour.
- MFA key rotation (D21): MultiFernet, MFA_ENCRYPTION_KEYS_PREVIOUS, CLI rotate-mfa-keys, config validation; tests/test_key_rotation.py (5). 159 tests pass on SQLite and PostgreSQL 16.
- Quick batch (D22/D23): request-ID middleware, JSON logging, `/health/ready`; `users.token_version` (migration 0006) revokes access tokens on credential changes; CodeQL workflow; GitHub Actions pinned by SHA. 179 tests pass on SQLite and PostgreSQL 16.
- Browser tests (D24): `e2e/` (Playwright 1.63.0 pinned, lockfile), seed script, CSP-faithful static server, 6 tests; CI job `e2e`. Verified by sabotaging CSP and CORS (tests fail) and 3 consecutive green runs.
- Ticket search, filters, sorting and CSV export (D25): `TicketFilter`, `services/export.py`, `GET /tickets/export.csv`, UI controls and Export button, `e2e/tests/search.spec.mjs`. 211 backend tests (SQLite + PostgreSQL) and 7 browser tests; verified by sabotaging LIKE escaping, CSV formula neutralisation and CORS `expose_headers`.