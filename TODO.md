# TODO.md (priority order)

## P0 — verify state first (unconfirmed at end of session 1)
- [x] README.md verified identical to the user's original (`9835b0d`) on `main` (session 2). The assistant's README text (install/config/API/SLA) is lost; offer to merge useful parts into the user's README (ask first).
- [ ] Check first GitHub Actions run of `.github/workflows/ci.yml` (never seen; GitHub API was rate-limited in session 2). `cryptography` was added to requirements → confirm `pip-audit` stays green in CI. (Session 2: the assistant never saw the CI result; user only replied "deu boa" — re-ask which run/status.)
- [ ] Manually test in a real browser the PATCH flows fixed in CORS: ticket priority change, user role change/deactivate. (Automated tests don't enforce CORS.)

## P1 — next development task
- [ ] Ask the user whether UI strings (pt-BR, `ui.js` + views + `index.html`) should also be translated to English, given the "everything in the repo in English" rule (D20). Do not translate without confirmation.
- [ ] Browser test of forced-enrolment + MFA screens (never run in a real browser).
- [ ] MFA polish: render QR code (needs a CSP-safe, dependency-free generator), encryption-key rotation (MultiFernet), e2e browser test of the MFA screens.

## P2 — backlog
- [ ] Add `.gitattributes` (`* text=auto eol=lf`) to stop CRLF noise (user has `core.autocrlf=true`; `git am` already tripped over local modifications once).
- [ ] README (user-owned) does not document MFA/enrolment/`MFA_*` env vars — offer a section (ask first).
- [ ] Password-reset by e-mail + e-mail notifications (new comment, status change, SLA at risk). Needs mail provider config.
- [ ] Ticket attachments (validate type/size, store outside web root, AV scan).
- [x] CI `postgres` job: migrations up, last migration reversible, no model drift (session 3). Still open: run the pytest suite itself against PostgreSQL (needs a conftest switch; row locks / `FOR UPDATE` paths are only covered by manual PG smoke tests).
- [ ] Commit the frontend e2e test (jsdom, runs against real API on SQLite) into the repo + CI; it currently exists only in the assistant sandbox.
- [ ] Redis-backed rate limiter (current one is in-memory, single process); configure `--proxy-headers`/`--forwarded-allow-ips` behind a proxy.
- [ ] TLS + HSTS reverse proxy config for production; make `API_BASE_URL` and nginx CSP `connect-src` configurable per environment.
- [ ] Revoke/denylist current access token on password change (today valid ≤15 min); serialize refresh across browser tabs.
- [ ] DB least privilege (separate migration user vs app user); Docker `HEALTHCHECK` for api; pin images by digest and Actions by SHA; CodeQL.
- [ ] SLA: business hours/holidays, configurable policies; ticket edit/delete UX; user list > 100 staff in assignee dropdown (limit=100 hard-coded in `views/ticket.js`).
- [ ] Add `bandit`/`pip-audit` to `requirements-dev.txt` (CI installs them ad hoc).

## Known limitations (documented in SECURITY.md)
In-memory rate limit · first-login enrolment is password-only (see D19) · no e-mail · SQLite dev mode has no row locks and cannot run migrations · two tabs refreshing simultaneously can log the user out.

## Done (see CHANGELOG_AI.md)
Docker/Alembic · roles · JWT auth w/ refresh rotation · tickets · user management · SLA · analytics · frontend (login, tickets, detail, users, account, analytics) · TOTP MFA (enforced for staff in production; session 2) · hardening (Host allow-list, body limit, no-store, CORS PATCH, CSP form-action) · CI + Dependabot · SECURITY.md.
