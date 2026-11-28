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
