class ServiceError(Exception):
    """Base for domain errors that map 1:1 to an HTTP response."""

    status_code = 400
    detail = "Bad request"

    def __init__(self, detail: str | None = None, headers: dict[str, str] | None = None) -> None:
        super().__init__(detail or self.detail)
        self.detail = detail or self.detail
        self.headers = headers


class NotFound(ServiceError):
    status_code = 404
    detail = "Not found"


class Forbidden(ServiceError):
    status_code = 403
    detail = "Forbidden"


class Conflict(ServiceError):
    status_code = 409
    detail = "Conflict"


class Invalid(ServiceError):
    status_code = 422
    detail = "Invalid request"


class TooManyRequests(ServiceError):
    status_code = 429
    detail = "Too many attempts. Try again later."
