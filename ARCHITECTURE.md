# ARCHITECTURE.md

## Layout
```
backend/app/
  main.py            app factory, middleware, routers, ServiceError handler, /health
  api/               HTTP layer only: auth.py users.py mfa.py tickets.py analytics.py system.py (health probes) deps.py (get_current_user, require_roles)
  services/          business rules + authorization: auth.py users.py mfa.py tickets.py analytics.py export.py errors.py
  schemas/           Pydantic I/O models (extra=forbid): auth user mfa ticket analytics
  models/            SQLAlchemy: user.py (User, Role) mfa.py (MfaRecoveryCode) refresh_token.py ticket.py (Ticket, TicketComment, TicketEvent, enums)
  core/              config.py security.py(argon2) tokens.py(JWT access/mfa/refresh) totp.py crypto.py(Fernet, MultiFernet) qr.py ratelimit.py sla.py middleware.py logging_config.py
  db/                base.py session.py(engine, get_db) types.py(GUID, works on PG+SQLite)
  cli.py             create-admin, reset-mfa, rotate-mfa-keys
backend/migrations/versions/  0001 users · 0002 refresh_tokens · 0003 tickets+comments+events · 0004 ticket SLA columns · 0005 MFA · 0006 users.token_version
backend/tests/       243 tests (SQLite in-memory by default, PostgreSQL via `TEST_DATABASE_URL`; 5 Redis tests need `TEST_REDIS_URL` and are skipped without it; fixture `client` overrides get_db; helpers: Actor in test_tickets.py, edit/now in test_sla.py)
e2e/                 Playwright browser tests (7) against the real API + CSP-faithful static server (D24)
frontend/            index.html, css/style.css, js/{main,api,dom,ui,qr}.js, js/views/{login,tickets,ticket,analytics,users,account}.js, nginx.conf
docker-compose.yml   db(postgres:16.4-alpine, no host port) · api(:8000) · web(:8080); host ports bound to 127.0.0.1
docker-compose.proxy.yml  production overlay: proxy(Caddy 2.10, :80/:443, automatic HTTPS + HSTS) at fixed 172.30.0.2; sets API FORWARDED_ALLOW_IPS/ALLOWED_ORIGINS/ALLOWED_HOSTS and web API_ORIGIN from APP_DOMAIN/API_DOMAIN (D30)
proxy/Caddyfile      app.<domain> → web:8080, api.<domain> → api:8000, HSTS, no Server header
```
Flow: `api/*` (parse/validate, deps) → `services/*` (rules, authz, audit logging, commit) → `models`. Domain errors are `ServiceError` subclasses
(`NotFound/Forbidden/Conflict/Invalid/TooManyRequests`, tickets.py has its own `TicketError` family) → one handler in `main.py` returns `{"detail": ...}`.

## Middleware (outermost first)
TrustedHost (`ALLOWED_HOSTS`) → BodySizeLimit (1 MiB; chunked body → 411) → CORS (origins from `ALLOWED_ORIGINS`, credentials, methods GET/POST/PATCH, headers Content-Type/Authorization) → SecurityHeaders (nosniff, X-Frame-Options, Referrer-Policy, Permissions-Policy, `Cache-Control: no-store`).
`/docs`,`/redoc`,`/openapi.json` disabled when `ENVIRONMENT=production`; `DEBUG=true` is rejected in production.

## Auth flow
- `POST /auth/login` → `{access_token, expires_in}` (JWT HS256, 15 min, claims sub/iss/iat/exp/jti/typ) + `refresh_token` cookie (opaque 384-bit, stored as SHA-256 in `refresh_tokens`, HttpOnly, SameSite=Strict, Path=/auth, Secure unless `ENVIRONMENT=development`, 7 days).
- `POST /auth/refresh`: Origin must be in CORS origins; rotates token (same `family_id`); reuse of a revoked token revokes the whole family. `POST /auth/logout` revokes the family.
- Login failures: identical 401, dummy-hash timing equalisation; limiter 5 fails/15 min per ip+email-hash, 30/15 min per ip (Redis in production, in-memory in dev/tests; D28).
Password change: 5 fails/15 min per user. Passwords 12–128 chars.
- **MFA:** if `users.mfa_enabled`, `/auth/login` returns `{mfa_required, mfa_token}` (JWT `typ=mfa`, 5 min, no cookie); `POST /auth/login/mfa {mfa_token, code}` (TOTP or recovery code) issues the session. If policy requires MFA (`staff_mfa_enforced`) and a technician/admin is not enrolled, `/auth/login` returns `{mfa_enrollment_required, enrollment_token}` (`typ=mfa_enroll`, 10 min) and `/auth/mfa-enrollment/{setup,enable}` enrol + open the session. See DECISIONS D17–D19. Setup responses include `qr_rows` (QR matrix from `core/qr.py`, drawn client-side as inline SVG by `frontend/js/qr.js`; CSP unchanged).
- Password change/reset, deactivation, role change → all user's refresh tokens revoked. Access token of a deactivated user stops working immediately (DB check per request).

## Data model (key columns)
- `users`: id(GUID) email(unique, lowercase) hashed_password role(requester|technician|admin, VARCHAR+CHECK) is_active mfa_enabled mfa_secret_enc(Fernet) mfa_last_step created_at updated_at
- `mfa_recovery_codes`: id user_id(FK CASCADE, indexed) code_hash(SHA-256) used_at created_at
- `refresh_tokens`: id user_id(FK CASCADE) family_id token_hash(unique) expires_at revoked_at created_at
- `tickets`: id title(≤200) description(≤10000) status(open|in_progress|waiting|resolved|closed) priority(low|medium|high|critical) requester_id(FK RESTRICT) assignee_id(FK SET NULL) created_at updated_at resolved_at first_response_at sla_response_due_at sla_resolution_due_at(indexed) sla_paused_seconds sla_paused_at
- `ticket_comments`: id ticket_id(CASCADE) author_id body(≤5000) internal created_at
- `ticket_events` (append-only audit): id ticket_id actor_id event_type(created|status_changed|priority_changed|assigned) old_value new_value created_at

## Tickets rules (`services/tickets.py`)
- Visibility: admin all; technician = assigned to self OR unassigned; requester = own. Mutations lock the row (`FOR UPDATE`, PG only).
- Transitions: open→{in_progress,waiting,closed}; in_progress→{waiting,resolved,open}; waiting→{in_progress,resolved}; resolved→{closed,open}; closed final. Requester may only: open→closed, resolved→closed, resolved→open. Staff moving an unassigned ticket to in_progress auto-assigns themself.
- Only staff: priority change, assign (technician only to self; admin to any active technician/admin), internal comments, events. `critical` priority only by staff. Closed tickets reject comments/assign/priority.
- Losing staff access (deactivate, role→requester) unassigns that user's non-closed tickets (+event).
- Users: admin-only CRUD; cannot modify self; cannot demote/deactivate last active admin (admins locked in id order).

## SLA (`core/sla.py`, wall-clock)
First response / resolution: critical 15m/4h, high 1h/8h, medium 4h/24h, low 8h/72h. `due = created_at + window + paused_seconds`. `waiting` pauses (sla_paused_at); leaving it adds elapsed to paused_seconds and recomputes. First response = first public comment or status change by staff who is not the requester. Statuses: ok, at_risk(≤20% window left), breached, met, met_late, paused, not_applicable. Computed on read (`Ticket.sla` property); `GET /tickets?overdue=true` filters in SQL.

## API (all JSON)
`/auth/{login,login/mfa,mfa-enrollment/setup,mfa-enrollment/enable,refresh,logout}` · `GET /users/me/mfa`, `POST /users/me/mfa/{setup,enable,disable,recovery-codes}`, admin `POST /users/{id}/mfa/reset` · `GET /users/me` · `POST /users/me/password` · admin: `POST|GET /users`, `GET|PATCH /users/{id}`, `POST /users/{id}/reset-password` ·
`POST|GET /tickets` (filters: status, priority, assigned_to_me, overdue, limit≤100, offset), `GET|PATCH /tickets/{id}` (PATCH = priority), `POST /tickets/{id}/{status|assign|comments}`, `GET /tickets/{id}/{comments|events}` ·
`GET /analytics/summary?days=1..365` (staff; technician scoped to visible tickets) · `GET /health`.

## Frontend
Hash router in `js/main.js` (`#/login`, `#/tickets`, `#/tickets/new`, `#/tickets/<uuid>`, `#/analytics`, `#/users`, `#/account`). `js/api.js`: `API_BASE_URL` imported from `js/config.js` (dev default `http://localhost:8000`; in Docker nginx serves a generated `/js/config.js` from `API_ORIGIN`), token in memory, single-flight refresh on 401, `credentials: "include"`. UI permission checks are hints only; the server enforces. nginx CSP: `default-src 'self'; connect-src 'self' ${API_ORIGIN}; form-action 'self'; frame-ancestors 'none'` (`frontend/nginx.conf` is a template rendered at container start from `API_ORIGIN`, default `http://localhost:8000`).

## Config (`backend/.env`, see `.env.example`)
ENVIRONMENT, DEBUG, ALLOWED_ORIGINS, ALLOWED_HOSTS(default localhost,127.0.0.1), DATABASE_URL, SECRET_KEY(≥32, placeholders rejected), ACCESS_TOKEN_EXPIRE_MINUTES(1–60), REFRESH_TOKEN_EXPIRE_DAYS(1–30), MFA_ENCRYPTION_KEY (Fernet; required in production), MFA_ENCRYPTION_KEYS_PREVIOUS (rotation, decrypt-only), MFA_ISSUER, MFA_REQUIRED_FOR_STAFF, FORWARDED_ALLOW_IPS (trusted proxies for X-Forwarded-For; IP/CIDR only, default loopback; read by uvicorn, validated by Settings), REDIS_URL (rate-limiter store; required with a password in production), POSTGRES_USER/PASSWORD/DB and REDIS_PASSWORD (compose only).

## Testing/CI
pytest runs on SQLite (default) and on PostgreSQL 16 in CI (`TEST_DATABASE_URL`; DB name must contain "test"). CI jobs: `backend` (ruff, bandit, pip-audit, pytest), `postgres` (migrations up, last migration reversible, no model drift, full suite on PG with a Redis service for the 5 Redis tests), `e2e` (Playwright, D24), `frontend` (syntax + unsafe-DOM-sink grep), `compose-smoke` (builds both images, starts the compose stack with production settings, migrates, checks `/health/ready`, the rendered `config.js`/CSP, non-root users, Redis auth and the login limiter; D29), `proxy-smoke` (same stack plus the Caddy overlay: HTTPS/HSTS, HTTP→HTTPS redirect, per-domain `config.js`, client IP vs forged `X-Forwarded-For`; D30); plus CodeQL and Dependabot. Actions are pinned by SHA.
- Tickets list query params: `status, priority, assigned_to_me, unassigned, assignee_id, overdue, q (≤100), created_from, created_to (YYYY-MM-DD), sort (created_at|updated_at|priority), order (asc|desc), limit, offset`. `GET /tickets/export.csv` (staff) takes the same filters.