from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

from app.api import analytics, auth, mfa, system, tickets, users
from app.core import ratelimit
from app.core.config import get_settings
from app.core.logging_config import configure_logging
from app.core.middleware import (
    BodySizeLimitMiddleware,
    RequestIdMiddleware,
    SecurityHeadersMiddleware,
)
from app.services.errors import ServiceError

settings = get_settings()
configure_logging(settings.log_level, settings.effective_log_format)
ratelimit.configure(settings.redis_url or None)

# Docs are exposed only outside production to reduce reconnaissance surface
# (endpoint enumeration, schema disclosure) for unauthenticated actors.
app = FastAPI(
    title="SupportFlow API",
    version="0.1.0",
    docs_url="/docs" if settings.environment != "production" else None,
    redoc_url="/redoc" if settings.environment != "production" else None,
    openapi_url="/openapi.json" if settings.environment != "production" else None,
    debug=settings.debug,
)

app.add_middleware(SecurityHeadersMiddleware)

# CORS is explicit and origin-scoped: no wildcard, methods/headers limited
# to what is actually used. Credentials are required for the HttpOnly
# refresh cookie, which is why wildcard origins are never acceptable here.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "Authorization"],
    # Without this the browser hides these headers from fetch() on cross-origin responses.
    expose_headers=["Content-Disposition", "X-Total-Count", "X-Export-Truncated"],
)

# Added last = outermost: bad Host headers and oversized bodies are rejected
# before any other processing happens.
app.add_middleware(BodySizeLimitMiddleware, max_bytes=1_048_576)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts)
# Outermost: even rejected requests (bad Host, oversized body) get an ID in logs and headers.
app.add_middleware(RequestIdMiddleware)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(mfa.router)
app.include_router(tickets.router)
app.include_router(analytics.router)
app.include_router(system.router)


@app.exception_handler(ServiceError)
async def service_error_handler(_: Request, exc: ServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers
    )


@app.get("/health", tags=["system"])
def health_check() -> dict:
    """Liveness probe.

    Returns a static, minimal payload only. Intentionally does not expose
    version numbers, hostnames, dependency status, or stack details —
    that information is only useful to an attacker probing the service.
    """
    return {"status": "ok"}