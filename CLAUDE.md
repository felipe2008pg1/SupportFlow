# CLAUDE.md — SupportFlow

Read this first, then `ARCHITECTURE.md`, `TODO.md`, `DECISIONS.md`, `CHANGELOG_AI.md`.

## Purpose
SupportFlow: role-based IT help desk / ITSM (tickets, SLA, users, analytics). Personal learning project on GitHub
(`felipe2008pg1/SupportFlow`), **security-first** (OWASP). Not production-audited. UI language: English (translated in session 3). Code/comments/docs: English.

## Stack
- Backend: Python 3.12, FastAPI 0.162, SQLAlchemy 2.0 (sync), Alembic, Pydantic v2 + pydantic-settings, PyJWT (HS256), argon2-cffi, cryptography (Fernet), uvicorn.
- DB: PostgreSQL 16 (Docker/prod). SQLite is supported **for local dev/tests only** (see DECISIONS D12).
- Frontend: vanilla HTML/CSS/ES modules, no build step, no dependencies. Served by nginx-unprivileged (Docker) or `python -m http.server 8080` (dev).
- Tooling: pytest, ruff, bandit, pip-audit, GitHub Actions (`.github/workflows/ci.yml`), Dependabot.

## Commands (run from `backend/`)
```
pytest -q                      # 243 tests (5 need TEST_REDIS_URL=redis://host:6379/0, skipped otherwise); set TEST_DATABASE_URL=postgresql+psycopg://...@host/<name containing "test"> to run them on PostgreSQL, SQLite in-memory; env defaults set in tests/conftest.py
ruff check .                   # must pass (E501 ignored)
bandit -q -r app -ll ; pip-audit -r requirements.txt
alembic upgrade head           # PostgreSQL only (migrations use PG types/functions)
python -m app.cli create-admin you@x.com   # password via prompt; there is NO public registration
python -m app.cli reset-mfa you@x.com      # last-resort MFA removal
python -m app.cli rotate-mfa-keys          # re-encrypt MFA secrets after rotating MFA_ENCRYPTION_KEY
# Browser tests (Playwright + real Chromium, own throw-away SQLite DB; backend venv active, Node 20+):
#   cd e2e; npm ci; npx playwright install chromium; npx playwright test
# Probes: GET /health (liveness), GET /health/ready (DB check). Every response has X-Request-ID.
uvicorn app.main:app --reload --port 8000
# SQLite dev without Docker: run `python dev_init.py` (creates tables) with env vars
# DATABASE_URL=sqlite:///./dev.db, SECRET_KEY (32+ chars), ALLOWED_ORIGINS=http://localhost:8080
# (empty by default => browser CORS errors), MFA_REQUIRED_FOR_STAFF=true (forces enrolment).
# Frontend: cd frontend; python -m http.server 8080
```
Frontend syntax check: `node --check` each file in `frontend/js`. Docker: `docker compose up -d --build` (needs `backend/.env`; `setup.ps1` generates it). The dev machine (Windows) has no Python, Node or Docker on PATH: every check runs in CI (`compose-smoke` covers Docker changes), so verify by pushing and reading Actions. After a multi-edit change, give the user a check that proves each edit landed (`git hash-object` against the sandbox, or `Select-String`) before committing. To debug a red CI, clone the pushed commit in the sandbox and run ruff/pytest there; the public GitHub API shows the failing job/step but not logs and rate-limits quickly.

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
- **Everything inside the repository (code, comments, docs, commit messages) must be in English** — explicit user rule. Only the chat replies are Portuguese.  The UI is English too (D20): new UI strings must be written in English.
- **Delivery = copy-paste edits (since session 4).** For code/doc changes send only the file path, a `find:` block and a `replace with:` block (no whole files, no patches); the user edits and commits. The `git am` workflow below is legacy and used only if the user asks for a patch. **Legacy:** Commit in the sandbox, `git format-patch -1 -o /mnt/user-data/outputs`, present the file. The sandbox clone and the user's clone have *different commit hashes*, so a patch only applies if every file it touches is byte-identical on both sides. Before sending a patch that touches a doc the user may have edited (`README.md`, `SECURITY.md`), ask for or inspect the state, or tell the user to apply with `git am --exclude=<file>` and edit that file with a small script. **Never overwrite a user-owned file without asking** (README incident, see CHANGELOG_AI).
- Give **one command block at a time**; never leave placeholders like `CAMINHO`/`HASH_...` (the user pastes literally). The patch lands in `Downloads`; locate it with `Get-ChildItem "$env:USERPROFILE\Downloads" -Filter "<prefix>*.patch" | Sort-Object LastWriteTime -Descending | Select-Object -First 1`. Always end with a read-only check (`git status -sb; git log --oneline -4`) and **ask for the output before suggesting `git push`**. Do not suggest `git am --abort` / discarding changes before inspecting.
- Environment: Windows/PowerShell, **no Docker** on this PC (SQLite dev mode; PostgreSQL verification is done in the assistant sandbox with `apt install postgresql`, which works). `core.autocrlf=true`. **Working clone: `C:\Users\FAMÍLIA\Documents\projetos_programação\supportflow_O\SupportFlow-new`** (fresh clone of GitHub, `origin/main` = source of truth). The sibling folder `...\supportflow_O\SupportFlow` is a stale pre-session-2 copy (untracked files, behind origin): do not use it.
- Known git pitfalls seen: a failed `git am` leaves `.git/rebase-apply`, which blocks the next `am` ("Stray .git/rebase-apply") — remove it only after confirming `HEAD`/`origin/main` with `git log` + `git ls-remote origin main`; `git am` refuses to run over local modifications ("does not match index").
- The assistant's sandbox is ephemeral and separate from the user's machine; the user's repo is the source of truth. Verify against the code, not memory. Full test suite takes ~100 s.

## Current state
Steps 1–9 done + hardening/CI/security report + TOTP MFA, **enforced for technicians/admins in production** (sessions 2/2b; see `CHANGELOG_AI.md`). `SECURITY.md` was translated to English by the user (edit target = English text). Next: see top of `TODO.md`.
