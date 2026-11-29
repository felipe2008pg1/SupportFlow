# TODO.md (priority order)

## P0 — verify state first (unconfirmed at end of session 1)
- [x] README.md verified identical to the user's original (`9835b0d`) on `main` (session 2). The assistant's README text (install/config/API/SLA) is lost; offer to merge useful parts into the user's README (ask first).
- [ ] Check first GitHub Actions run of `.github/workflows/ci.yml` (never seen; GitHub API was rate-limited in session 2). `cryptography` was added to requirements → confirm `pip-audit` stays green in CI. (Session 2: user reported the push/CI went fine; exact CI result not seen by the assistant.)
- [ ] Manually test in a real browser the PATCH flows fixed in CORS: ticket priority change, user role change/deactivate. (Automated tests don't enforce CORS.)

## P1 — next development task
- [ ] **Enforce MFA for staff**: setting `MFA_REQUIRED_FOR_STAFF` + forced enrolment at login (limited enrolment-only token) — enrolment is optional today.
- [ ] MFA polish: render QR code (needs a CSP-safe, dependency-free generator), encryption-key rotation (MultiFernet), e2e browser test of the MFA screens.

## P2 — backlog
- [ ] Password-reset by e-mail + e-mail notifications (new comment, status change, SLA at risk). Needs mail provider config.
- [ ] Ticket attachments (validate type/size, store outside web root, AV scan).
- [ ] Add PostgreSQL service to CI and run the suite (or a PG smoke job) — currently PG-only code is untested in CI.
- [ ] Commit the frontend e2e test (jsdom, runs against real API on SQLite) into the repo + CI; it currently exists only in the assistant sandbox.
- [ ] Redis-backed rate limiter (current one is in-memory, single process); configure `--proxy-headers`/`--forwarded-allow-ips` behind a proxy.
- [ ] TLS + HSTS reverse proxy config for production; make `API_BASE_URL` and nginx CSP `connect-src` configurable per environment.
- [ ] Revoke/denylist current access token on password change (today valid ≤15 min); serialize refresh across browser tabs.
- [ ] DB least privilege (separate migration user vs app user); Docker `HEALTHCHECK` for api; pin images by digest and Actions by SHA; CodeQL.
- [ ] SLA: business hours/holidays, configurable policies; ticket edit/delete UX; user list > 100 staff in assignee dropdown (limit=100 hard-coded in `views/ticket.js`).
- [ ] Add `bandit`/`pip-audit` to `requirements-dev.txt` (CI installs them ad hoc).

## Known limitations (documented in SECURITY.md)
In-memory rate limit · MFA optional (not enforced) · no e-mail · SQLite dev mode has no row locks and cannot run migrations · two tabs refreshing simultaneously can log the user out.

## Done (see CHANGELOG_AI.md)
Docker/Alembic · roles · JWT auth w/ refresh rotation · tickets · user management · SLA · analytics · frontend (login, tickets, detail, users, account, analytics) · TOTP MFA (optional; session 2) · hardening (Host allow-list, body limit, no-store, CORS PATCH, CSP form-action) · CI + Dependabot · SECURITY.md.
