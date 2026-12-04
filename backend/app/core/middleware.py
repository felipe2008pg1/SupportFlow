import re
import uuid

from starlette.datastructures import MutableHeaders
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging_config import request_id_var


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Adds baseline security headers to every response.

    - X-Content-Type-Options: nosniff
        Prevents the browser from MIME-sniffing a response away from the
        declared Content-Type (mitigates some XSS/content-confusion attacks).
    - X-Frame-Options: DENY
        Prevents this API's responses from being framed, mitigating
        clickjacking. (This is a JSON API; there is nothing legitimate to
        embed in an iframe.)
    - Referrer-Policy: strict-origin-when-cross-origin
        Limits how much of the request URL is leaked via the Referer header
        on cross-origin navigations/requests.
    - Permissions-Policy
        Explicitly disables powerful browser features this API never uses.

    Not included here: Strict-Transport-Security (HSTS). HSTS is only
    correct when the connection is actually served over HTTPS. Locally we
    run over plain HTTP, and enabling HSTS there would make browsers force
    HTTPS on localhost, breaking development. HSTS belongs at the TLS
    termination point (reverse proxy/load balancer) in production — see
    README "Production hardening" section.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "geolocation=(), microphone=(), camera=()"
        )
        # API responses carry private data: never let browsers/proxies store them.
        response.headers.setdefault("Cache-Control", "no-store")
        return response


_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9._-]{8,64}")


class RequestIdMiddleware:
    """Tags every request with an ID (accepts a well-formed inbound X-Request-ID from a proxy,
    otherwise generates one), exposes it to the logs and echoes it in the response header.

    Pure ASGI (not BaseHTTPMiddleware) so the contextvar reaches sync endpoints and their logs.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        inbound = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        request_id = inbound if _REQUEST_ID_RE.fullmatch(inbound) else uuid.uuid4().hex
        token = request_id_var.set(request_id)

        async def send_with_id(message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            request_id_var.reset(token)


class BodySizeLimitMiddleware:
    """Rejects oversized request bodies before they are read (CWE-770).

    Enforced on the declared Content-Length (the HTTP server guarantees the
    body matches it). Chunked uploads have no declared size, so they are
    refused with 411 on methods that carry a body; no legitimate client of
    this JSON API needs them.
    """

    _BODY_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

    def __init__(self, app, max_bytes: int = 1_048_576) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.lower(): v for k, v in scope["headers"]}
        length = headers.get(b"content-length")
        if length is not None:
            try:
                too_big = int(length) > self.max_bytes
            except ValueError:
                await self._reject(scope, receive, send, 400, "Invalid Content-Length")
                return
            if too_big:
                await self._reject(scope, receive, send, 413, "Request body too large")
                return
        elif scope["method"] in self._BODY_METHODS and b"chunked" in headers.get(
            b"transfer-encoding", b""
        ).lower():
            await self._reject(scope, receive, send, 411, "Content-Length required")
            return
        await self.app(scope, receive, send)

    @staticmethod
    async def _reject(scope, receive, send, status: int, detail: str) -> None:
        from starlette.responses import JSONResponse

        await JSONResponse({"detail": detail}, status_code=status)(scope, receive, send)
