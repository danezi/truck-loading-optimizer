"""Password hashing with scrypt from the standard library (PD-01; ADR-0028).

scrypt is a memory-hard password hash (RFC 7914) listed by the OWASP Password Storage Cheat
Sheet. The parameters N = 2^14, r = 8, p = 5 (16 MiB per hash) are one of its equivalent
minimum settings (secondary source, risk R1); they keep 32 concurrent logins within about half
a gigabyte. A stored hash names its parameters, so they can be raised later without breaking
existing accounts::

    scrypt$<log2 N>$<r>$<p>$<salt, base64>$<hash, base64>

Comparison is constant-time. Passwords are never logged or returned.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from typing import Final

__all__ = ["MAX_PASSWORD_LENGTH", "MIN_PASSWORD_LENGTH", "hash_password", "verify_password"]

#: Shortest accepted password (NIST SP 800-63B asks for at least 8; the project asks for 12).
MIN_PASSWORD_LENGTH: Final = 12
#: Longest accepted password: bounds the work per login attempt.
MAX_PASSWORD_LENGTH: Final = 1024

_LOG2_N: Final = 14
_R: Final = 8
_P: Final = 5
_SALT_BYTES: Final = 16
_HASH_BYTES: Final = 32
_MAXMEM: Final = 64 * 1024 * 1024


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _derive(password: str, salt: bytes, log2_n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**log2_n, r=r, p=p,
                          maxmem=_MAXMEM, dklen=_HASH_BYTES)  # fmt: skip


def hash_password(password: str) -> str:
    """The stored form of a password, with a fresh random salt.

    Raises:
        ValueError: If the password is shorter or longer than allowed.

    Example:
        >>> verify_password("correct horse battery", hash_password("correct horse battery"))
        True
    """
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(f"a password has {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} "
                         "characters")  # fmt: skip
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = _derive(password, salt, _LOG2_N, _R, _P)
    return f"scrypt${_LOG2_N}${_R}${_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    """True if ``password`` matches ``stored``; a malformed hash never matches."""
    if len(password) > MAX_PASSWORD_LENGTH:
        return False
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt" or not all(p.isdecimal() for p in parts[1:4]):
        return False
    log2_n, r, p = (int(x) for x in parts[1:4])
    # Bounded so that a stored hash can never ask for more work or memory than allowed.
    if not (10 <= log2_n <= 17 and 1 <= r <= 16 and 1 <= p <= 8):
        return False
    if 128 * r * 2**log2_n > _MAXMEM // 2:
        return False
    try:
        salt = base64.b64decode(parts[4], validate=True)
        digest = base64.b64decode(parts[5], validate=True)
        return hmac.compare_digest(_derive(password, salt, log2_n, r, p), digest)
    except ValueError:
        return False
