"""Tests for tools/api/web_contract.py (plan step P2.19; IN-01; ADR-0052).

Acceptance criterion: a contract test fails when a web feature has no public route.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import web_contract as contract

SPEC = {
    "paths": {
        "/health": {"get": {}},
        "/v1/auth/login": {"post": {}},
        "/v1/auth/sso/start": {"post": {}},
        "/v1/auth/sso/callback": {"post": {}},
        "/v1/auth/logout": {"post": {}},
        "/v1/auth/me": {"get": {}},
        "/v1/plans": {"get": {"x-tlo-api-key-scope": "plans:read"},
                      "post": {"x-tlo-api-key-scope": "plans:write"}},
        "/v1/assistant/messages": {"post": {}},
        # Closed to keys and listed in NOT_FOR_KEYS: managed by administrators only (P2.22).
        "/v1/api-keys": {"get": {}, "post": {}},
        "/v1/api-keys/{key_id}/rotate": {"post": {}},
        "/v1/api-keys/{key_id}/revoke": {"post": {}},
        "/v1/webhooks": {"get": {}, "post": {}},
        "/v1/webhooks/{subscription_id}/rotate-secret": {"post": {}},
        "/v1/webhooks/{subscription_id}/disable": {"post": {}},
        "/v1/webhooks/{subscription_id}/deliveries": {"get": {}},
        "/v1/webhooks/deliveries/{delivery_id}/resend": {"post": {}},
        # The single sign-on screen (P2.72): tenant-wide administrators only.
        "/v1/auth/oidc/config": {"get": {}, "put": {}, "delete": {}},
        "/v1/auth/saml/config": {"get": {}, "put": {}, "delete": {}},
    }
}  # fmt: skip


def web_app(tmp_path: Path, files: dict[str, str]) -> tuple[Path, Path]:
    """A web source tree and a spec file under ``tmp_path``."""
    root = tmp_path / "src"
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    spec = tmp_path / "openapi.json"
    spec.write_text(json.dumps(SPEC), encoding="utf-8")
    return root, spec


@pytest.mark.req("IN-01")
def test_the_web_app_keeps_the_public_contract() -> None:
    assert contract.check() == []
    assert contract.main() == 0


@pytest.mark.req("IN-01")
def test_a_web_feature_without_a_public_route_fails(tmp_path: Path) -> None:
    root, spec = web_app(tmp_path, {"features/report.ts": (
        'await api.GET("/v1/plans", {});\n'
        'await api.POST(\n  "/v1/fleet-report",\n  { body },\n);\n')})  # fmt: skip
    assert contract.check(root, spec) == ["POST /v1/fleet-report: not in the public API spec"]


@pytest.mark.req("IN-01")
def test_a_web_feature_closed_to_api_keys_fails(tmp_path: Path) -> None:
    root, spec = web_app(tmp_path, {"chat.tsx": 'api.POST("/v1/assistant/messages", {})'})
    found = contract.check(root, spec)
    assert len(found) == 1
    assert found[0].startswith("POST /v1/assistant/messages: API keys cannot use it")


def test_signing_in_and_out_needs_no_scope(tmp_path: Path) -> None:
    root, spec = web_app(tmp_path, {"app/SignIn.tsx": (
        'api.POST("/v1/auth/login", {}); api.GET("/v1/auth/me"); api.GET("/health");\n'
        'api.POST("/v1/auth/logout")')})  # fmt: skip
    assert contract.check(root, spec) == []


@pytest.mark.req("IN-01")
def test_an_untyped_request_fails(tmp_path: Path) -> None:
    root, spec = web_app(tmp_path, {"lib/raw.ts": "fetch(`/v1/plans/${id}/document.pdf`)"})
    found = contract.check(root, spec)
    assert len(found) == 1
    assert "untyped API call '/v1/plans/${id}/document.pdf (lib/raw.ts)'" in found[0]


@pytest.mark.req("IN-01")
@pytest.mark.parametrize("text", ["api.GET(path, {})", "api.POST(`/v1/plans`)",
                                  'const base = "/v1"; fetch(base + "/plans")'])  # fmt: skip
def test_a_path_the_tool_cannot_read_fails(tmp_path: Path, text: str) -> None:
    root, spec = web_app(tmp_path, {"lib/dynamic.ts": text})
    found = contract.check(root, spec)
    assert found
    assert all(f.startswith("untyped API call") for f in found)


def test_tests_stories_and_generated_types_are_not_the_app(tmp_path: Path) -> None:
    root, spec = web_app(tmp_path, {
        "api/schema.d.ts": '"/v1/unknown": {}',
        "features/plan.test.ts": 'api.GET("/v1/unknown")',
        "ui/Button.stories.tsx": 'api.GET("/v1/unknown")',
        "test/server.ts": 'fetch("/v1/unknown")',
    })  # fmt: skip
    assert contract.sources(root) == []
    assert contract.check(root, spec) == []


def test_a_stale_exemption_is_reported() -> None:
    spec = {"paths": {"/health": {"get": {}}, "/v1/auth/login": {"get": {}}}}
    found = contract.problems([], [], spec)
    assert "POST /v1/auth/login: listed in NOT_FOR_KEYS but not in the spec" in found


def test_main_reports_problems(monkeypatch: pytest.MonkeyPatch,
                               capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    monkeypatch.setattr(contract, "check", lambda: ["GET /v1/x: not in the public API spec"])
    assert contract.main() == 1
    assert "not in the public API spec" in capsys.readouterr().err
