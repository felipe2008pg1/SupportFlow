# TODO.md (priority order)

## P0 — verify state first (unconfirmed at end of session 1)
- [x] README.md verified identical to the user's original (`9835b0d`) on `main` (session 2). The assistant's README text (install/config/API/SLA) is lost; offer to merge useful parts into the user's README (ask first).
- [ ] Check first GitHub Actions run of `.github/workflows/ci.yml` (never seen; GitHub API was rate-limited in session 2). `cryptography` was added to requirements → confirm `pip-audit` stays green in CI. (Session 2: the assistant never saw the CI result; user only replied "deu boa" — re-ask which run/status.)
- [ ] Manually test in a real browser the PATCH flows fixed in CORS: ticket priority change, user role change/deactivate. (Automated tests don't enforce CORS.)

## P1 — next development task
- [x] UI translated to English (session 3, D20). Re-check all screens in a browser for leftover Portuguese or layout overflow (English strings have different lengths).
- [ ] Browser test of forced-enrolment + MFA screens (never run in a real browser).
- [x] MFA QR code (session 3): server-side matrix (`core/qr.py`, segno) drawn client-side as inline SVG (`frontend/js/qr.js`), CSP unchanged.
- [x] MFA key rotation via MultiFernet (session 3, D21): `MFA_ENCRYPTION_KEYS_PREVIOUS` + `python -m app.cli rotate-mfa-keys`.

## P2 — backlog
- [x] `.gitattributes` (`* text=auto eol=lf`) and `*.db` in `.gitignore` (session 3).
- [ ] README (user-owned) does not document MFA/enrolment/`MFA_*` env vars — offer a section (ask first).
- [ ] Password-reset by e-mail + e-mail notifications (new comment, status change, SLA at risk). Needs mail provider config.
- [ ] Ticket attachments (validate type/size, store outside web root, AV scan).
- [x] CI `postgres` job: migrations up, last migration reversible, no model drift (session 3). The full pytest suite also runs on PostgreSQL in CI (`TEST_DATABASE_URL`, session 3).
- [x] Frontend e2e tests committed and run in CI (Playwright, D24, session 3; supersedes the ad hoc jsdom test).
- [x] Redis-backed rate limiter, required in production, fail closed (D28). The compose `redis` service and the limiter are verified end to end by the `compose-smoke` job (D29); not yet exercised in a real deployment.
- [x] `FORWARDED_ALLOW_IPS` validated at startup, `--proxy-headers` explicit in the Dockerfile (D27). The proxy overlay sets it to the proxy's fixed address (D30).
- [x] `API_BASE_URL` and nginx CSP `connect-src` configurable per environment via `API_ORIGIN` (D26). Verified in CI by the `compose-smoke` job (D29).
- [x] TLS + HSTS reverse proxy: Caddy overlay `docker-compose.proxy.yml` (D30), verified in CI by `proxy-smoke`. Not yet used on a real domain.
- [ ] Deployment runbook (`DEPLOY.md`): server prep, a production `backend/.env` (`setup.ps1` only generates development values), first admin via the CLI, backups of the `pgdata` and `caddy_data` volumes.
- [x] Access tokens are revoked on password change/reset, role change, deactivation and MFA removal (token versioning, D22). Still open: logout does not revoke the current access token (≤15 min); serialize refresh across browser tabs.
- [ ] DB least privilege (separate migration user vs app user); Docker `HEALTHCHECK` for api; pin Docker images by digest. (CodeQL and Actions pinned by SHA: done in session 3.)
- [ ] SLA: business hours/holidays, configurable policies; ticket edit/delete UX; user list > 100 staff in assignee dropdown (limit=100 hard-coded in `views/ticket.js`).
- [x] `bandit`/`pip-audit` pinned in `requirements-dev.txt` (session 3).

## Known limitations (documented in SECURITY.md)
In-memory rate limiter outside production (Redis is required there) · first-login enrolment is password-only (see D19) · no e-mail · SQLite dev mode has no row locks and cannot run migrations · two tabs refreshing simultaneously can log the user out.

## Done (see CHANGELOG_AI.md)
Docker/Alembic · roles · JWT auth w/ refresh rotation · tickets · user management · SLA · analytics · frontend (login, tickets, detail, users, account, analytics) · TOTP MFA (enforced for staff in production; session 2) · hardening (Host allow-list, body limit, no-store, CORS PATCH, CSP form-action) · CI + Dependabot · SECURITY.md.
- [x] Request ID + JSON logs + `/health/ready`; access-token versioning (D22/D23); CodeQL workflow; Actions pinned by SHA (session 3).
- [x] Playwright browser tests in CI (D24, session 3): auth, MFA enrolment/second factor/recovery codes, ticket lifecycle, admin user management.
- [x] Ticket search/filters/sort and CSV export (D25, session 3).