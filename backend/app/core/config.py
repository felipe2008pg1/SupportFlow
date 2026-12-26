import ipaddress
from functools import lru_cache
from typing import List, Literal
from urllib.parse import urlsplit

from pydantic import Field, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables (and .env locally).

    Design decisions:
    - No default for `database_url`: a missing value must fail startup, not
      silently fall back to an insecure or wrong connection.
    - `extra="forbid"`: an unrecognized env var indicates a config typo/bug
      and should be caught immediately rather than ignored.
    - `debug=True` is rejected when `environment=production` (see validator
      below), preventing accidental production debug mode, which can leak
      stack traces and enable interactive debuggers (CWE-489).
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="forbid",
        case_sensitive=False,
    )

    environment: str = Field(
        default="development",
        pattern="^(development|staging|production)$",
        description="Deployment environment. Controls docs exposure and debug validation.",
    )
    debug: bool = Field(default=False)

    # Comma-separated allowed origins for CORS. Empty by default: CORS is
    # opt-in and must be explicitly configured. A bare "*" is accepted as a
    # literal value here but the CORS middleware setup rejects combining it
    # with credentials, per OWASP CORS guidance.
    allowed_origins: str = Field(default="")

    # Comma-separated hostnames this API answers to (Host header allow-list,
    # defends against Host header injection / DNS rebinding). Set the real
    # domain(s) in production, e.g. ALLOWED_HOSTS=api.example.com
    allowed_hosts: str = Field(default="localhost,127.0.0.1")

    database_url: str = Field(
        ...,
        description="PostgreSQL DSN, e.g. postgresql+psycopg://user:pass@host:5432/db",
    )

    # Signs access tokens (HS256). Required, >= 32 chars, no placeholder values.
    secret_key: str = Field(..., min_length=32)
    access_token_expire_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=30)

    # Fernet key (urlsafe base64, 32 bytes) that encrypts TOTP secrets at rest.
    # Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    # Optional outside production: when empty, a key is derived from SECRET_KEY (HKDF).
    # Required in production so rotating SECRET_KEY cannot lock users out of MFA.
    mfa_encryption_key: str = Field(default="")
    # Retired keys (comma-separated), used only to DECRYPT while rotating MFA_ENCRYPTION_KEY.
    # Procedure: `python -m app.cli rotate-mfa-keys`, then empty this variable.
    mfa_encryption_keys_previous: str = Field(default="")
    # Technicians/admins must have MFA. None (default) = enforced in production only,
    # so local development keeps working without an authenticator app.
    mfa_required_for_staff: bool | None = Field(default=None)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # None (default) = JSON lines in production, readable text otherwise.
    log_format: Literal["text", "json"] | None = Field(default=None)
    # Proxies whose X-Forwarded-For/-Proto headers uvicorn may trust, so the client IP used
    # for rate limiting and audit logs is the real one. uvicorn reads this same variable
    # itself; it is declared here so a bad value fails fast at startup. Only IP addresses or
    # CIDR networks of the reverse proxy: never "*" or a /0 network, which would let any
    # client spoof its IP and dodge the per-IP login limiter.
    forwarded_allow_ips: str = Field(default="127.0.0.1,::1")
    # Shared store for the rate limiters: redis://:password@host:6379/0 (or rediss:// for TLS).
    # Required in production, where several workers/replicas must share one set of counters.
    # Empty = per-process memory (development and tests only).
    redis_url: str = Field(default="")
    # Never read by the application: only the docker-compose `redis` service uses it (it must
    # match the password inside REDIS_URL). Declared because extra="forbid" parses the same .env.
    redis_password: str = Field(default="")
    # Label shown in authenticator apps.
    mfa_issuer: str = Field(default="SupportFlow", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9 ._-]+$")

    # These three are never read by the application itself — they exist
    # solely so docker-compose's `db` service can pick them up via the same
    # .env file (the official postgres image requires them as env vars).
    # They are declared here anyway, with safe empty defaults, because this
    # Settings class also parses that same .env file locally (outside
    # Docker), and extra="forbid" would otherwise reject a correctly
    # filled-out .env for keys it doesn't recognize.
    postgres_user: str = Field(default="")
    postgres_password: str = Field(default="")
    postgres_db: str = Field(default="")

    @field_validator("debug")
    @classmethod
    def debug_disabled_in_production(cls, v: bool, info: ValidationInfo) -> bool:
        if info.data.get("environment") == "production" and v:
            raise ValueError("DEBUG must be False when ENVIRONMENT=production")
        return v

    @field_validator("secret_key")
    @classmethod
    def secret_key_not_placeholder(cls, v: str) -> str:
        if v.upper().startswith("CHANGE_ME"):
            raise ValueError("SECRET_KEY must be replaced with a generated random value")
        return v

    @field_validator("mfa_encryption_key", "mfa_encryption_keys_previous")
    @classmethod
    def mfa_keys_are_valid_fernet_keys(cls, v: str, info: ValidationInfo) -> str:
        if not v:
            return v
        from cryptography.fernet import Fernet

        keys = [k.strip() for k in v.split(",") if k.strip()] if info.field_name.endswith("previous") else [v]
        for key in keys:
            try:
                Fernet(key.encode())
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{info.field_name.upper()} must contain valid Fernet keys") from exc
        return v

    @field_validator("forwarded_allow_ips")
    @classmethod
    def forwarded_allow_ips_are_specific_networks(cls, v: str) -> str:
        entries = [e.strip() for e in v.split(",") if e.strip()]
        if not entries:
            raise ValueError("FORWARDED_ALLOW_IPS must list at least one IP address or network")
        for entry in entries:
            try:
                network = ipaddress.ip_network(entry, strict=False)
            except ValueError as exc:
                raise ValueError(
                    "FORWARDED_ALLOW_IPS entries must be IP addresses or CIDR networks"
                ) from exc
            if network.prefixlen == 0:
                raise ValueError("FORWARDED_ALLOW_IPS must not trust every address (/0)")
        return v

    @field_validator("redis_url")
    @classmethod
    def redis_url_is_a_redis_url(cls, v: str) -> str:
        if not v:
            return v
        try:
            parts = urlsplit(v)
            parts.port  # noqa: B018 - raises ValueError on a malformed port
        except ValueError as exc:
            raise ValueError("REDIS_URL is not a valid URL") from exc
        if parts.scheme not in ("redis", "rediss") or not parts.hostname:
            raise ValueError("REDIS_URL must look like redis://:password@host:6379/0")
        return v

    @model_validator(mode="after")
    def redis_required_in_production(self) -> "Settings":
        if self.environment == "production":
            if not self.redis_url:
                raise ValueError("REDIS_URL is required when ENVIRONMENT=production")
            if not urlsplit(self.redis_url).password:
                raise ValueError("REDIS_URL must include a password when ENVIRONMENT=production")
        return self

    @model_validator(mode="after")
    def mfa_key_required_in_production(self) -> "Settings":
        if self.environment == "production" and not self.mfa_encryption_key:
            raise ValueError("MFA_ENCRYPTION_KEY is required when ENVIRONMENT=production")
        if self.mfa_encryption_keys_previous and not self.mfa_encryption_key:
            raise ValueError("MFA_ENCRYPTION_KEYS_PREVIOUS requires MFA_ENCRYPTION_KEY")
        return self

    @property
    def mfa_previous_keys(self) -> tuple[str, ...]:
        return tuple(k.strip() for k in self.mfa_encryption_keys_previous.split(",") if k.strip())

    @property
    def effective_log_format(self) -> str:
        return self.log_format or ("json" if self.environment == "production" else "text")

    @property
    def staff_mfa_enforced(self) -> bool:
        if self.mfa_required_for_staff is None:
            return self.environment == "production"
        return self.mfa_required_for_staff

    @property
    def cookie_secure(self) -> bool:
        # Secure cookies need HTTPS; keep plain-HTTP local dev working.
        return self.environment != "development"

    @property
    def trusted_hosts(self) -> List[str]:
        return [host.strip() for host in self.allowed_hosts.split(",") if host.strip()]

    @property
    def cors_origins(self) -> List[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor. Used as a FastAPI dependency later so
    settings are parsed once and can still be overridden in tests.
    """
    return Settings()
