"""API settings from the environment, validated at start-up (CLAUDE.md section 2.5).

Every setting is read from a ``TLO_*`` environment variable and validated with Pydantic; an
unknown variable or an invalid value stops the start-up with a clear message instead of a
silent fallback, and the message never repeats the value. Secrets never get a default here:
they come from the environment (CLAUDE.md section 2.7) and are typed ``SecretStr``.

| Variable | Default | Meaning |
| --- | --- | --- |
| ``TLO_ENV`` | ``development`` | ``development``, ``test`` or ``production`` (no docs UI) |
| ``TLO_LOG_LEVEL`` | ``INFO`` | ``DEBUG``, ``INFO``, ``WARNING`` or ``ERROR`` |
| ``TLO_REQUEST_TIMEOUT_S`` | ``30`` | Longest time a request may take (s), above 0, at most 600 |
| ``TLO_MAX_BODY_BYTES`` | ``5000000`` | Largest accepted request body (bytes), 1024 to 100000000 |
| ``TLO_MAX_CONCURRENT_REQUESTS`` | ``32`` | Requests served at once, 1 to 1000 |
| ``TLO_DATABASE_URL`` | none | SQLAlchemy URL of PostgreSQL (a secret: never logged) |
| ``TLO_SESSION_TTL_S`` | ``28800`` | Lifetime of a sign-in session (s), 300 to 604800 |
| ``TLO_LOGIN_MAX_FAILURES`` | ``5`` | Wrong passwords in a row before a lock, 3 to 20 |
| ``TLO_LOGIN_LOCK_S`` | ``900`` | Lock after too many wrong passwords (s), 60 to 86400 |
| ``TLO_MAX_CONCURRENT_LOGINS`` | ``4`` | Logins checked at once (503 beyond), 1 to 64 |
| ``TLO_LOGIN_RATE_PER_MIN`` | ``30`` | Login attempts per tenant and minute (429), 5 to 10000 |
| ``TLO_API_KEY_RATE_PER_MIN`` | ``600`` | Requests per API key and minute (429), 1 to 100000 |
| ``TLO_PLAN_WORKERS`` | ``2`` | Plan computations run at once (background threads), 1 to 32 |
| ``TLO_PLAN_MAX_PENDING`` | ``8`` | Computations queued or running before 503, 1 to 1000 |
| ``TLO_PLAN_WAIT_S`` | ``10`` | Wait before answering 202 (s), below the timeout; see plan_wait |
| ``TLO_PLAN_SEARCH_BUDGET_S`` | ``30`` | Time budget of the improvement search (s), 1 to 3600 |
| ``TLO_PLAN_SPLIT_LIMIT_S`` | ``120`` | Longest time of a split over vehicles (s), 1 to 3600 |
| ``TLO_AI_ENABLED`` | ``false`` | Offer the AI assistant and photo measurement (ADR-0031) |
| ``TLO_AI_TIMEOUT_S`` | ``15`` | Longest wait for an AI answer (s), 1 to 60, below the timeout |
| ``TLO_AI_MAX_CONCURRENT`` | ``4`` | AI calls at once (503 ``ai_unavailable`` beyond), 1 to 64 |
| ``TLO_WEBHOOK_SIGNING_KEY`` | none | Key the webhook secrets derive from (a secret, >= 32 chars) |
| ``TLO_WEBHOOK_TIMEOUT_S`` | ``10`` | Longest wait for a webhook receiver (s), 1 to 30 |
| ``TLO_WEBHOOK_ALLOW_HTTP`` | ``false`` | Allow ``http://`` targets (never in production) |
| ``TLO_OIDC_REDIRECT_URI`` | none | The web app's ``/auth/callback`` address: turns SSO on |
| ``TLO_OIDC_SECRET_KEY`` | none | Key that encrypts stored client secrets (a secret, >= 32 chars) |
| ``TLO_OIDC_TIMEOUT_S`` | ``5`` | Wait per provider request (s), at most oidc_budget |
| ``TLO_OIDC_ALLOW_HTTP`` | ``false`` | Allow ``http://`` providers (never in production) |
| ``TLO_OIDC_PRIVATE_HOSTS`` | none | Host names (comma-separated) of self-hosted providers |
| ``TLO_SAML_BASE_URL`` | none | The API's public address: turns SAML sign-in on (ADR-0055) |
| ``TLO_LASHING_MODE`` | ``off`` | ``pilot``: accept the top-over lashing mode (ADR-0079) |
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, model_validator

__all__ = ["Environment", "LashingMode", "LogLevel", "Settings", "SettingsError", "load_settings"]

_PREFIX: Final = "TLO_"
#: An http(s) address in printable ASCII without spaces.
_URL: Final = r"^https?://[\x21-\x7e]+$"
#: Host names separated by commas (spaces allowed around them).
_HOSTS: Final = r"^[A-Za-z0-9.:\[\], -]*$"


class SettingsError(ValueError):
    """Raised when an environment variable holds an invalid setting."""


class Environment(StrEnum):
    """Where the API runs; production serves no interactive documentation or schema."""

    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    """Log levels accepted for ``TLO_LOG_LEVEL``."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class LashingMode(StrEnum):
    """Whether the API accepts load lists in the top-over lashing mode (ADR-0079 section 4).

    The mode makes straps a condition of a plan's validity while its EN 12195-1 values are not
    yet compared with the standard (ADR-0075 point 6). It is therefore accepted only by pilot
    deployments, whose users are known; every other deployment refuses it (``off``).
    """

    OFF = "off"
    PILOT = "pilot"


class Settings(BaseModel):
    """Validated API settings (see the module table)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    env: Environment = Environment.DEVELOPMENT
    log_level: LogLevel = LogLevel.INFO
    request_timeout_s: Annotated[float, Field(gt=0, le=600)] = 30.0
    max_body_bytes: Annotated[int, Field(ge=1024, le=100_000_000)] = 5_000_000
    max_concurrent_requests: Annotated[int, Field(ge=1, le=1000)] = 32
    database_url: SecretStr | None = None
    session_ttl_s: Annotated[int, Field(ge=300, le=604_800)] = 28_800
    login_max_failures: Annotated[int, Field(ge=3, le=20)] = 5
    login_lock_s: Annotated[int, Field(ge=60, le=86_400)] = 900
    max_concurrent_logins: Annotated[int, Field(ge=1, le=64)] = 4
    login_rate_per_min: Annotated[int, Field(ge=5, le=10_000)] = 30
    api_key_rate_per_min: Annotated[int, Field(ge=1, le=100_000)] = 600
    plan_workers: Annotated[int, Field(ge=1, le=32)] = 2
    plan_max_pending: Annotated[int, Field(ge=1, le=1000)] = 8
    plan_wait_s: Annotated[float, Field(ge=0, le=300)] | None = None
    plan_search_budget_s: Annotated[float, Field(ge=1, le=3600)] = 30.0
    plan_split_limit_s: Annotated[float, Field(ge=1, le=3600)] = 120.0
    ai_enabled: bool = False
    ai_timeout_s: Annotated[float, Field(ge=1, le=60)] | None = None
    ai_max_concurrent: Annotated[int, Field(ge=1, le=64)] = 4
    webhook_signing_key: SecretStr | None = None
    webhook_timeout_s: Annotated[float, Field(ge=1, le=30)] = 10.0
    webhook_allow_http: bool = False
    oidc_redirect_uri: Annotated[str, Field(max_length=2048, pattern=_URL)] | None = None
    oidc_secret_key: SecretStr | None = None
    oidc_timeout_s: Annotated[float, Field(ge=1, le=30)] | None = None
    oidc_allow_http: bool = False
    oidc_private_hosts: Annotated[str, Field(max_length=2048, pattern=_HOSTS)] = ""
    saml_base_url: Annotated[str, Field(max_length=1024, pattern=_URL)] | None = None
    lashing_mode: LashingMode = LashingMode.OFF

    @model_validator(mode="after")
    def _wait_below_timeout(self) -> Settings:
        if self.plan_wait_s is not None and self.plan_wait_s >= self.request_timeout_s:
            raise ValueError("plan_wait_s must be below request_timeout_s")
        if self.ai_timeout_s is not None and self.ai_timeout_s >= self.request_timeout_s:
            raise ValueError("ai_timeout_s must be below request_timeout_s")
        key = self.webhook_signing_key
        if key is not None and len(key.get_secret_value()) < 32:
            raise ValueError("webhook_signing_key must have at least 32 characters")
        if self.webhook_allow_http and self.env is Environment.PRODUCTION:
            raise ValueError("webhook_allow_http is for development only")
        return self._oidc_checks()

    def _oidc_checks(self) -> Settings:
        oidc_key = self.oidc_secret_key
        if oidc_key is not None and len(oidc_key.get_secret_value()) < 32:
            raise ValueError("oidc_secret_key must have at least 32 characters")
        if self.oidc_allow_http and self.env is Environment.PRODUCTION:
            raise ValueError("oidc_allow_http is for development only")
        redirect = self.oidc_redirect_uri
        if redirect is not None:
            if "#" in redirect:
                raise ValueError("oidc_redirect_uri must not contain a fragment")
            if redirect.startswith("http://") and not self.oidc_allow_http:
                raise ValueError("oidc_redirect_uri must start with https://")
        base = self.saml_base_url
        if base is not None:
            # It becomes TLO's entity ID and the address providers post to (ADR-0055).
            if any(mark in base for mark in "?#") or base.endswith("/"):
                raise ValueError("saml_base_url must have no query, fragment or trailing slash")
            if base.startswith("http://") and not self.oidc_allow_http:
                raise ValueError("saml_base_url must start with https://")
        if self.oidc_timeout_s is not None and self.oidc_timeout_s > self.oidc_budget:
            raise ValueError("oidc_timeout_s must not exceed half of request_timeout_s nor 12 s")
        return self

    @property
    def oidc_budget(self) -> float:
        """How long all provider requests of one sign-in step may take together (s).

        A callback makes up to four requests (discovery, token, keys, keys again); together
        they end within 12 s, so the web app (which waits 15 s) gets the answer, and within
        half of a shorter request timeout.
        """
        return min(12.0, self.request_timeout_s / 2)

    @property
    def oidc_hosts(self) -> frozenset[str]:
        """The hosts of ``TLO_OIDC_PRIVATE_HOSTS``, lower-case.

        Only these may be local names or private addresses; metadata and link-local
        addresses stay refused. For a self-hosted provider of a single-tenant deployment:
        every tenant may name a listed host (T32).
        """
        return frozenset(h.strip().lower() for h in self.oidc_private_hosts.split(",") if h.strip())

    @property
    def oidc_timeout(self) -> float:
        """How long one identity provider request may take (s).

        ``oidc_timeout_s`` when set; else 5 s, or the whole :attr:`oidc_budget` if shorter.
        """
        if self.oidc_timeout_s is not None:
            return self.oidc_timeout_s
        return min(5.0, self.oidc_budget)

    @property
    def ai_timeout(self) -> float:
        """How long a request waits for an AI answer before the forms-only answer (s).

        ``ai_timeout_s`` when set; else 15 s, or two thirds of a shorter request timeout, so
        that the client gets ``ai_unavailable`` rather than a request timeout.
        """
        if self.ai_timeout_s is not None:
            return self.ai_timeout_s
        return min(15.0, self.request_timeout_s * 2 / 3)

    @property
    def plan_wait(self) -> float:
        """How long a plan request waits before answering 202 (s).

        ``plan_wait_s`` when set; else 10 s, or two thirds of the request timeout when that
        is shorter, so that a request always answers before it times out. 10 s stays below the
        web app's own request timeout (15 s, ``apps/web/src/api/client.ts``): a plan the server
        stores is never lost to a client that has given up (P1.51).
        """
        if self.plan_wait_s is not None:
            return self.plan_wait_s
        return min(10.0, self.request_timeout_s * 2 / 3)


def load_settings(environ: Mapping[str, str]) -> Settings:
    """Read the ``TLO_*`` variables of an environment into validated settings.

    Unknown ``TLO_*`` variables are refused, so that a typo never goes unnoticed.

    Args:
        environ: The environment, e.g. ``os.environ``.

    Returns:
        The settings.

    Raises:
        SettingsError: If a variable is unknown or holds an invalid value.

    Example:
        >>> load_settings({"TLO_REQUEST_TIMEOUT_S": "5"}).request_timeout_s
        5.0
    """
    values = {k[len(_PREFIX) :].lower(): v for k, v in environ.items() if k.startswith(_PREFIX)}
    try:
        return Settings.model_validate(values)
    except ValidationError as error:
        problems = "; ".join(
            f"{_PREFIX}{'.'.join(str(p) for p in e['loc']).upper()}: {e['msg']}"
            for e in error.errors()
        )
        raise SettingsError(f"invalid settings: {problems}") from error
