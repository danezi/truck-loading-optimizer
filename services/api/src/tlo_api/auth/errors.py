"""Authentication errors shared by sessions and API keys (ADR-0028, ADR-0051)."""

from __future__ import annotations

__all__ = ["AuthError"]


class AuthError(Exception):
    """Raised for any failed login or invalid token or key; the message never says why."""
