"""Webhook secrets and signatures (P2.20; IN-01; ADR-0053).

**Secrets.** No webhook secret is stored. Each one is derived when needed:
``whsec_`` + base64url(HMAC-SHA256(signing key, "tlo-webhook-secret-v1:<id>:<version>")),
where the signing key is the server's ``TLO_WEBHOOK_SIGNING_KEY`` and ``<id>`` the
subscription identifier. A database dump therefore holds no secret; rotating a subscription's
secret raises its version. Changing the server key changes every secret at once (a
deliberate, documented emergency switch).

**Signatures.** Each delivery carries ``TLO-Signature: t=<unix seconds>,v1=<hex>``, where
``v1`` is HMAC-SHA256(secret, "<t>." + body). The receiver recomputes it over the raw body,
compares in constant time and refuses a ``t`` more than 5 minutes away from its clock
(replays). The scheme follows the widely used "timestamp.body" pattern.

Example:
    >>> secret = derive_secret(b"k" * 32, "8b0c...", 1)
    >>> secret.startswith("whsec_")
    True
    >>> signature(secret, 1700000000, b"{}").startswith("t=1700000000,v1=")
    True
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from typing import Final

__all__ = ["HEADER", "SECRET_PREFIX", "TOLERANCE_S", "derive_secret", "signature"]

#: The request header that carries the signature.
HEADER: Final = "TLO-Signature"

#: Prefix of every webhook secret, so that secret scanners can find a leaked one.
SECRET_PREFIX: Final = "whsec_"  # noqa: S105 - a prefix, not a secret

#: Domain-separation label of the secret derivation; changing it changes every secret.
_DOMAIN: Final = "tlo-webhook-secret-v1"

#: Largest accepted distance between the signature time and the receiver's clock (s).
TOLERANCE_S: Final = 300


def derive_secret(signing_key: bytes, subscription_id: str, version: int) -> str:
    """The secret of one subscription at one version.

    Args:
        signing_key: The server's signing key (``TLO_WEBHOOK_SIGNING_KEY``, UTF-8 bytes).
        subscription_id: The subscription identifier.
        version: The secret version (1, raised at each rotation).
    """
    # The label separates this use of the key from any other (domain separation).
    label = f"{_DOMAIN}:{subscription_id}:{version}".encode()
    digest = hmac.new(signing_key, label, hashlib.sha256)
    return SECRET_PREFIX + base64.urlsafe_b64encode(digest.digest()).decode().rstrip("=")


def signature(secret: str, timestamp: int, body: bytes) -> str:
    """The ``TLO-Signature`` header value for ``body`` sent at ``timestamp`` (Unix seconds)."""
    mac = hmac.new(secret.encode(), str(timestamp).encode() + b"." + body, hashlib.sha256)
    return f"t={timestamp},v1={mac.hexdigest()}"
