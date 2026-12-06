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
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

__all__ = ["Environment", "LogLevel", "Settings", "SettingsError", "load_settings"]

_PREFIX: Final = "TLO_"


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


class Settings(BaseModel):
    """Validated API settings (see the module table)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    env: Environment = Environment.DEVELOPMENT
    log_level: LogLevel = LogLevel.INFO
    request_timeout_s: Annotated[float, Field(gt=0, le=600)] = 30.0
    max_body_bytes: Annotated[int, Field(ge=1024, le=100_000_000)] = 5_000_000
    max_concurrent_requests: Annotated[int, Field(ge=1, le=1000)] = 32
    database_url: SecretStr | None = None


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
