# CLAUDE.md — SupportFlow

Read this first, then `ARCHITECTURE.md`, `TODO.md`, `DECISIONS.md`, `CHANGELOG_AI.md`.

## Purpose
SupportFlow: role-based IT help desk / ITSM (tickets, SLA, users, analytics). Personal learning project on GitHub
(`felipe2008pg1/SupportFlow`), **security-first** (OWASP). Not production-audited. UI language: pt-BR. Code/comments: English.

## Stack
- Backend: Python 3.12, FastAPI 0.162, SQLAlchemy 2.0 (sync), Alembic, Pydantic v2 + pydantic-settings, PyJWT (HS256), argon2-cffi, cryptography (Fernet), uvicorn.
- DB: PostgreSQL 16 (Docker/prod). SQLite is supported **for local dev/tests only** (see DECISIONS D12).
- Frontend: vanilla HTML/CSS/ES modules, no build step, no dependencies. Served by nginx-unprivileged (Docker) or `python -m http.server 8080` (dev).
- Tooling: pytest, ruff, bandit, pip-audit, GitHub Actions (`.github/workflows/ci.yml`), Dependabot.

## Commands (run from `backend/`)
```
pytest -q                      # 152 tests, SQLite in-memory; env defaults set in tests/conftest.py
ruff check .                   # must pass (E501 ignored)
bandit -q -r app -ll ; pip-audit -r requirements.txt
alembic upgrade head           # PostgreSQL only (migrations use PG types/functions)
python -m app.cli create-admin you@x.com   # password via prompt; there is NO public registration
python -m app.cli reset-mfa you@x.com      # last-resort MFA removal
uvicorn app.main:app --reload --port 8000
```
Frontend syntax check: `node --check` each file in `frontend/js`. Docker: `docker compose up -d --build` (needs `backend/.env`; `setup.ps1` generates it).

## Rules (do not break)
1. **Authorization lives in the service layer**: row visibility is applied *inside every ticket query* (`visible_to` in `services/tickets.py`). Unseen/missing tickets both return 404. Never add a ticket query without it.
2. **Role/is_active are read from the DB on every request** (not trusted from the JWT).
3. All inputs go through Pydantic schemas with `extra="forbid"` and length limits. No raw SQL except Alembic backfill with bind params.
4. **Frontend must never use innerHTML/outerHTML/insertAdjacentHTML/eval/document.write** (CI greps for them). Build DOM with `h()` from `js/dom.js` (text nodes only). CSP is `style-src 'self'`: no inline `style=` attributes; set sizes via CSSOM (`el.style.width = ...`).
5. Access token stays **in memory only** in the frontend. Refresh token is an HttpOnly cookie (`Path=/auth`, SameSite=Strict).
6. New env vars must be declared in `Settings` (`extra="forbid"` rejects unknown keys) and in `.env.example`.
7. Any new CORS method/header the frontend needs must be added in `main.py` (frontend uses GET/POST/PATCH; a missing method only fails in a real browser, not in tests).
8. Migrations: sequential ids (`0005`…), enums as VARCHAR+CHECK (`native_enum=False`), explicit `ix_*` index names. Keep model and migration in sync manually (no autogenerate was used).
9. SQLite returns naive datetimes: use `aware()` from `app/core/sla.py` when comparing timestamps in Python.
10. Never commit `backend/.env`, `*.db`, `.venv`.

## Working with this user (important)
- Replies in **Portuguese (pt-BR)**, direct and concise; senior-engineer tone; call out flawed assumptions; production-ready, secure code.
- For edits to **existing files**: show `Find:` / `Replace with:` blocks (only the changed snippet). For **new files**: full content. For multi-file deliveries a zip has worked well (the user asked to save tokens). **Never overwrite a user-owned file (e.g. README.md) without asking** — this already caused an incident (see CHANGELOG_AI).
- Give **one command block at a time**; never leave placeholders like `CAMINHO`/`HASH_...` in commands (the user pastes literally). Add a check command (`Test-Path`, `git status`) after file operations.
- User is on Windows/PowerShell, **no admin rights** on the second PC (Docker not installable there → SQLite dev mode). Paths seen: working copy `C:\dev\SupportFlow`, git clone `C:\dev\SupportFlow-repo` (files copied with `robocopy`, excluding `.env`, `.venv`, `*.db`).
- The assistant's sandbox is ephemeral and separate from the user's machine; the user's repo is the source of truth. Verify against the code, not memory.

## Current state
Steps 1–9 done + hardening/CI/security report + optional TOTP MFA (session 2; see `CHANGELOG_AI.md`). Next: see top of `TODO.md`.
