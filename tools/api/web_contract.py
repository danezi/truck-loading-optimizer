"""Contract test: every API call of the web app is in the public v1 spec (P2.19; IN-01; ADR-0052).

The web app is one client of the public API among others: anything it can do, an ERP or a TMS
must be able to do through the documented schema. This tool reads the web app's sources and
the committed ``docs/api/openapi.json`` and reports:

- a call to an operation the spec does not have;
- a call to an operation API keys cannot use (no ``x-tlo-api-key-scope``), unless it is one
  of :data:`NOT_FOR_KEYS` (signing people in and out);
- a ``/v1/...`` string outside a typed ``api.GET(...)`` (or POST, PUT, PATCH, DELETE) call:
  a raw request this tool could not check.

Usage::

    uv run python tools/api/web_contract.py   # exit 1 and list the problems, if any

Example:
    >>> sorted(web_calls('api.GET("/v1/plans", {})')[0])
    [('GET', '/v1/plans')]
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[2]
WEB_SOURCES: Final = ROOT / "apps" / "web" / "src"
SPEC_PATH: Final = ROOT / "docs" / "api" / "openapi.json"

#: Operations the web app calls that API keys never need, with the reason.
NOT_FOR_KEYS: Final[Mapping[tuple[str, str], str]] = {
    ("GET", "/health"): "public health check, no credentials needed",
    ("POST", "/v1/auth/login"): "people sign in; machine clients use API keys (ADR-0051)",
    ("POST", "/v1/auth/sso/start"): "people sign in with their company's identity provider "
    "(ADR-0054, ADR-0055); machine clients use API keys",
    ("POST", "/v1/auth/sso/callback"): "the second step of that sign-in (ADR-0055)",
    ("POST", "/v1/auth/logout"): "ends a session of a person; keys are revoked instead",
    ("GET", "/v1/auth/me"): "the signed-in person's profile; a key has no profile",
    # The integration screen (P2.22): a key never manages keys or webhooks (ADR-0051, ADR-0053).
    ("GET", "/v1/api-keys"): "key management is for tenant-wide administrators only (ADR-0051)",
    ("POST", "/v1/api-keys"): "a key never creates keys (ADR-0051)",
    ("POST", "/v1/api-keys/{key_id}/rotate"): "a key never rotates keys (ADR-0051)",
    ("POST", "/v1/api-keys/{key_id}/revoke"): "a key never revokes keys (ADR-0051)",
    ("GET", "/v1/webhooks"): "webhooks are managed by tenant-wide administrators (ADR-0053)",
    ("POST", "/v1/webhooks"): "a webhook sends every site's events: an administrator decides",
    ("POST", "/v1/webhooks/{subscription_id}/rotate-secret"): "secrets are an administrator's",
    ("POST", "/v1/webhooks/{subscription_id}/disable"): "webhooks are an administrator's",
    ("GET", "/v1/webhooks/{subscription_id}/deliveries"): "the delivery log is an administrator's",
    ("POST", "/v1/webhooks/deliveries/{delivery_id}/resend"): "resending is an administrator's",
    # The single sign-on screen (P2.72): who may sign in is a tenant-wide administrator's (T21).
    ("GET", "/v1/auth/oidc/config"): "identity provider settings are for tenant-wide "
    "administrators only (ADR-0054)",
    ("PUT", "/v1/auth/oidc/config"): "a key never decides who may sign in (ADR-0054)",
    ("DELETE", "/v1/auth/oidc/config"): "a key never turns sign-in off (ADR-0054)",
    ("GET", "/v1/auth/saml/config"): "identity provider settings are for tenant-wide "
    "administrators only (ADR-0055)",
    ("PUT", "/v1/auth/saml/config"): "a key never decides who may sign in (ADR-0055)",
    ("DELETE", "/v1/auth/saml/config"): "a key never turns sign-in off (ADR-0055)",
}

_SCOPE: Final = "x-tlo-api-key-scope"
_CALL: Final = re.compile(r"\bapi\.(GET|POST|PUT|PATCH|DELETE)\(\s*\"([^\"]+)\"")
_ANY_CALL: Final = re.compile(r"\bapi\.(GET|POST|PUT|PATCH|DELETE)\(\s*([^\s)])")
_LITERAL: Final = re.compile(r"[\"'`](/v1(?:/[^\"'`]*)?)[\"'`/]")


def sources(root: Path) -> list[Path]:
    """The web app's source files, without tests, stories, test helpers and generated types."""
    found = []
    for path in sorted([*root.rglob("*.ts"), *root.rglob("*.tsx")]):
        name, parts = path.name, path.relative_to(root).parts
        if name == "schema.d.ts" or ".test." in name or ".stories." in name or "test" in parts:
            continue
        found.append(path)
    return found


def web_calls(text: str) -> tuple[set[tuple[str, str]], list[str]]:
    """The typed calls of a source text, and the ``/v1/`` strings outside them.

    Returns:
        ``{(method, path)}`` and the raw ``/v1/...`` strings no typed call covers.
    """
    calls, covered = set(), set()
    for match in _CALL.finditer(text):
        calls.add((match.group(1), match.group(2)))
        covered.add(match.start(2) - 1)  # the opening quote of the path
    raw = [m.group(1) for m in _LITERAL.finditer(text) if m.start() not in covered]
    # A typed call whose path is not a plain string literal cannot be checked either.
    raw += [f"api.{m.group(1)}(<not a string literal>)" for m in _ANY_CALL.finditer(text)
            if m.group(2) != '"']  # fmt: skip
    return calls, raw


def problems(calls: Iterable[tuple[str, str]], raw: Iterable[str],
             spec: Mapping[str, Any]) -> list[str]:  # fmt: skip
    """Every way the web calls break the contract; empty when they keep it."""
    found = [f"untyped API call {path!r}: use the typed client (api.GET, api.POST, ...)"
             for path in sorted(set(raw))]  # fmt: skip
    for method, path in sorted(set(calls)):
        operation = spec.get("paths", {}).get(path, {}).get(method.lower())
        if operation is None:
            found.append(f"{method} {path}: not in the public API spec")
        elif _SCOPE not in operation and (method, path) not in NOT_FOR_KEYS:
            found.append(f"{method} {path}: API keys cannot use it (no {_SCOPE}); open it to "
                         "a scope or explain why in NOT_FOR_KEYS")  # fmt: skip
    for method, path in sorted(NOT_FOR_KEYS):
        if method.lower() not in spec.get("paths", {}).get(path, {}):
            found.append(f"{method} {path}: listed in NOT_FOR_KEYS but not in the spec")
    return found


def check(web_root: Path = WEB_SOURCES, spec_path: Path = SPEC_PATH) -> list[str]:
    """The contract problems of the web app at ``web_root`` against ``spec_path``."""
    calls: set[tuple[str, str]] = set()
    raw: list[str] = []
    for path in sources(web_root):
        found, untyped = web_calls(path.read_text(encoding="utf-8"))
        calls |= found
        raw.extend(f"{u} ({path.relative_to(web_root).as_posix()})" for u in untyped)
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    return problems(calls, raw, spec)


def main() -> int:
    """Print the problems; 1 when there are any."""
    found = check()
    for problem in found:
        print(problem, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
