# Security Report — SupportFlow

Scope: API (FastAPI), database (PostgreSQL/SQLite), frontend (plain HTML/JS), Docker, and CI.  
Method: manual code review, static analysis (`bandit`), dependency auditing (`pip-audit`), over 200 automated tests (including unauthorized access, sessions, XSS, CORS, and rate limits), and migration and query tests against a real PostgreSQL database. Status: **personal/study project, not yet independently audited**.

## 1. Vulnerabilities Found and Fixed

| # | Issue | Risk | Fix |
|---|----------|-------|----------|
| 1 | CORS only allowed `GET`/`POST`, but the frontend uses `PATCH` | Browser functionality failure (user priority, role, and status); tests without CORS did not detect it | Added `PATCH`; preflight tests (unexpected origins and `PUT`/`DELETE` remain blocked) |
| 2 | No `Host` header validation | Host header injection, DNS rebinding (CWE-20) | `TrustedHostMiddleware` with an `ALLOWED_HOSTS` allowlist |
| 3 | No request body size limit | Resource exhaustion (CWE-770) | 1 MiB limit (413); chunked uploads without a specified size are rejected (411) |
| 4 | API responses had no `Cache-Control` header | Private data could be cached by browsers/proxies | `Cache-Control: no-store` on all responses |
| 5 | Frontend CSP did not include `form-action` | Forms could be redirected through injected content | `form-action 'self'` |
| 6 | Web container ran as root; API exposed on `0.0.0.0` | Expanded attack surface | `nginx-unprivileged` and ports bound only to `127.0.0.1` |
| 7 | API dependencies were incomplete/unpinned (`fastapi`, `uvicorn`) | Broken builds and uncontrolled versions | Pinned versions; `pip-audit` in CI; Dependabot |

## 2. Implemented Security Controls (OWASP Top 10)

- **A01 Broken Access Control:** roles (requester/technician/admin) enforced server-side; visibility rules are included in *every* query (anti-IDOR); unauthorized and nonexistent tickets return the same 404 response; administrators cannot modify their own accounts or remove the last active admin.
- **A02 Cryptographic Failures:** passwords hashed with Argon2id (automatic rehashing); refresh tokens stored only as SHA-256 hashes; JWT HS256 with a mandatory 32+ character secret key, rejecting example values.
- **A03 Injection/XSS:** parameterized SQLAlchemy queries (no string-built SQL); inputs validated with Pydantic (`extra=forbid`, size limits); frontend uses `textContent` (no `innerHTML`), with a restrictive CSP and CI verification.
- **A04 Insecure Design:** state machine validated server-side; `SELECT … FOR UPDATE` to prevent race conditions; SLA and audit records (`ticket_events`) are immutable by design.
- **A05 Security Misconfiguration:** `/docs` disabled in production; `DEBUG` prohibited in production; security headers (nosniff, X-Frame-Options, Referrer-Policy, Permissions-Policy, CSP); containers run as non-root.
- **A06 Vulnerable and Outdated Components:** pinned versions, `pip-audit` and `bandit` in CI, weekly Dependabot scans.
- **A07 Identification and Authentication Failures:** identical error messages and equalized response timing (preventing user enumeration); login attempt limits per account/IP; 15-minute access tokens stored in memory; refresh tokens in `HttpOnly` + `SameSite=Strict` cookies with rotation and reuse detection (revokes the entire token family); password changes/resets revoke all sessions.
- **A08 Software and Data Integrity Failures:** no unsafe deserialization; typed responses; versioned migrations.
- **A09 Security Logging and Monitoring Failures:** `supportflow.security` logger (login attempts, failures, blocks, token reuse, role changes, and password changes), with email addresses represented only by short hashes and passwords or tokens never logged.
- **A10 Server-Side Request Forgery (SSRF):** the application does not make outbound requests to URLs supplied by users.
- **CSRF:** cookie-based endpoints (`/auth/refresh`, `/auth/logout`) protected by `SameSite=Strict` and `Origin` validation; all other endpoints use `Authorization: Bearer` (not automatically sent by the browser).

## 3. Remaining Risks (Known and Unaddressed)

1. **TLS/HSTS come from the optional Caddy overlay (`docker-compose.proxy.yml`, D30).** It is mandatory in production: the `Secure` cookie attribute only takes effect over HTTPS. HSTS is `max-age=31536000; includeSubDomains`, deliberately without `preload`. The Caddy container runs as root with only `NET_BIND_SERVICE`; certificates live in the `caddy_data` volume. The API and web host ports are loopback-only: never publish them, the proxy must be the only way in.
2. **Rate limiting:** shared through Redis, which is required in production (`REDIS_URL` with a password; D28). If Redis is unreachable the limiter fails closed (logins answer 429, `/health/ready` is 503), so an outage cannot be used to brute-force passwords or TOTP codes, at the cost of blocking logins during the outage. Counters are not persisted: a Redis restart resets them. In development and tests the limiter is in-process memory.3. **Client IP behind a proxy:** uvicorn trusts `X-Forwarded-For` only from the addresses in `FORWARDED_ALLOW_IPS` (default: loopback). Behind a reverse proxy, set it to the proxy's address or network; otherwise every client shares the proxy's IP in rate limiting and audit logs. `*` and `/0` networks are rejected at startup because they would let any client spoof its IP. The limiter itself is still in-memory (risk 2).
4. **MFA (TOTP) is mandatory for technicians/admins in production** (`MFA_REQUIRED_FOR_STAFF`); first-time enrolment is protected only by the password (D19), and there is no "forgot password" flow (password resets are performed by an admin).
5. **Logout does not invalidate the current access token** (valid for up to 15 minutes). Password changes/resets, MFA removal, role changes and deactivation revoke access tokens immediately (token versioning, D22).
6. **Two browser tabs refreshing the session simultaneously** may trigger reuse detection and log the user out (a side effect of the security mechanism).
7. **Database uses a single user** that owns the schema. A separate user for migrations and a lower-privilege user for the application are recommended.
8. **Secrets stored in a `.env` file:** use a secrets manager in production.
9. **Docker images are pinned by tag, not by digest.** (GitHub Actions are pinned by SHA.)
10. **No network-layer DDoS protection** (WAF/CDN) or automated backups.
11. **SQLite (development) does not support row-level locking;** race condition protections apply to PostgreSQL.
12. **CSP `connect-src` and the API URL come from `API_ORIGIN`** (default `http://localhost:8000`); set it to the real API origin before deployment. The value is operator-controlled and not validated: it must be a plain `scheme://host[:port]` origin.

## 4. Recommendations

- Before deployment: the TLS proxy overlay (real `APP_DOMAIN`/`API_DOMAIN`, DNS pointing at the host, ports 80/443 open), `ENVIRONMENT=production`, actual `ALLOWED_HOSTS`/`ALLOWED_ORIGINS` values, a unique `SECRET_KEY`, and `REDIS_URL` (required in production).
- Rotate `MFA_ENCRYPTION_KEY` (MultiFernet) and implement email-based password recovery.
- Pin Docker images by digest; enable *secret scanning* on GitHub (CodeQL code scanning is already configured).
- Conduct an independent penetration test before handling real third-party data.
- Attachments (if added): validate file types and sizes, store files outside the web root, and scan them with antivirus software.

## 5. How to Report a Vulnerability

Open a private *security advisory* on GitHub (**Security → Report a vulnerability**).