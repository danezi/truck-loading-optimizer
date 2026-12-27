"""Encryption of stored client secrets: AES-256-GCM bound to the tenant (P2.23; ADR-0054).

A provider's client secret must be readable by the API (it authenticates at the token
endpoint), so it cannot be hashed. It is encrypted with a key derived by HKDF-SHA256 from
``TLO_OIDC_SECRET_KEY``, which lives in the environment, never in the database or a backup.
The tenant id is the associated data: a ciphertext copied into another tenant's row does not
decrypt. Stored form: version byte ``0x01``, 12-byte random nonce, ciphertext with its tag.

Example:
    >>> import uuid
    >>> box = SecretBox("k" * 32)
    >>> tenant = uuid.UUID(int=1)
    >>> box.open(tenant, box.seal(tenant, "s3cret"))
    's3cret'
"""

from __future__ import annotations

import os
import uuid
from typing import Final

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

__all__ = ["SecretBox", "SecretBoxError"]

_VERSION: Final = b"\x01"
_NONCE: Final = 12
#: Domain separation: this key is used for nothing else.
_INFO: Final = b"tlo oidc client secret v1"


class SecretBoxError(ValueError):
    """A stored secret cannot be decrypted (other key, other tenant, or changed bytes)."""


class SecretBox:
    """Seals and opens client secrets with a key derived from the server's secret key."""

    def __init__(self, server_key: str) -> None:
        """Derive the AES-256 key from ``server_key`` (at least 32 characters)."""
        if len(server_key) < 32:
            raise ValueError("the server key must have at least 32 characters")
        kdf = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_INFO)
        self._aead = AESGCM(kdf.derive(server_key.encode("utf-8")))

    def seal(self, tenant_id: uuid.UUID, secret: str) -> bytes:
        """Encrypt ``secret`` for ``tenant_id``."""
        nonce = os.urandom(_NONCE)
        return _VERSION + nonce + self._aead.encrypt(nonce, secret.encode("utf-8"),
                                                     tenant_id.bytes)  # fmt: skip

    def open(self, tenant_id: uuid.UUID, sealed: bytes) -> str:
        """Decrypt a secret sealed for ``tenant_id``.

        Raises:
            SecretBoxError: If it was sealed with another key, for another tenant, or changed.
        """
        if sealed[:1] != _VERSION or len(sealed) <= 1 + _NONCE:
            raise SecretBoxError("unknown secret format")
        nonce, data = sealed[1 : 1 + _NONCE], sealed[1 + _NONCE :]
        try:
            return self._aead.decrypt(nonce, data, tenant_id.bytes).decode("utf-8")
        except InvalidTag:
            raise SecretBoxError("the secret cannot be decrypted") from None
