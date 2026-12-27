"""Tests for the API foundation (plan step P1.25, IN-01).

Acceptance criteria: invalid requests return typed 4xx errors with field details; the OpenAPI
schema is generated and published in docs/api.md (tools/api/tests).
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tlo_api.auth.deps import current_principal
from tlo_api.auth.principal import Grant, Principal, PrincipalKind, Role
from tlo_api.main import create_app
from tlo_api.observability import JsonFormatter
from tlo_api.settings import Environment, LogLevel, Settings, SettingsError, load_settings

TEST = Settings(env=Environment.TEST)

SIZE = {"length_cm": 60, "width_cm": 40, "height_cm": 40}
BOX = {"reference": "B", "designation": "Box", "gross_mass_kg": 20,
       "shape": {"kind": "box", "size": SIZE}}  # fmt: skip


#: A signed-in planner, for the routes that need a role (authentication: test_auth.py).
PLANNER = Principal(subject_id=uuid.uuid4(), tenant_id=uuid.uuid4(),
                    grants=frozenset({Grant(Role.PLANNER)}), kind=PrincipalKind.USER)  # fmt: skip


def client(settings: Settings = TEST, app: FastAPI | None = None) -> TestClient:
    app = app or create_app(settings)
    app.dependency_overrides[current_principal] = lambda: PLANNER
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.req("IN-01", "SA-05")
def test_a_valid_load_list_is_checked() -> None:
    body = {"name": "Move", "lines": [{"id": "boxes", "article": BOX, "quantity": 3}]}
    response = client().post("/v1/load-lists/check", json=body)
    assert response.status_code == 200
    assert response.json()["units"] == 3
    assert isinstance(response.json()["findings"], list)


@pytest.mark.req("IN-01")
def test_an_invalid_body_gets_a_typed_422_with_field_paths() -> None:
    body = {"name": "Move", "lines": [{"id": "boxes", "article": BOX, "quantity": 0},
                                      {"id": "bad id!", "article": BOX}]}  # fmt: skip
    response = client().post("/v1/load-lists/check", json=body)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    paths = {d["path"] for d in error["details"]}
    assert {"lines.0.quantity", "lines.1.id"} <= paths
    assert all(d["message"] and d["type"] for d in error["details"])
    assert error["request_id"] == response.headers["X-Request-ID"]


@pytest.mark.req("IN-01")
def test_a_domain_rule_breach_is_a_422_too() -> None:
    body = {"name": "Move", "lines": [{"id": "a", "article": BOX}, {"id": "a", "article": BOX}]}
    error = client().post("/v1/load-lists/check", json=body).json()["error"]
    assert error["code"] == "validation_error"
    assert any("unique" in d["message"] for d in error["details"])


@pytest.mark.req("IN-01")
def test_malformed_json_and_unknown_fields_are_refused() -> None:
    raw = client().post("/v1/load-lists/check", content=b"{",
                        headers={"content-type": "application/json"})  # fmt: skip
    assert raw.status_code == 422
    extra = {"name": "Move", "lines": [{"id": "a", "article": BOX}], "surprise": 1}
    error = client().post("/v1/load-lists/check", json=extra).json()["error"]
    assert "surprise" in {d["path"] for d in error["details"]}


@pytest.mark.req("IN-01")
def test_http_errors_have_the_same_typed_shape() -> None:
    api = client()
    missing = api.get("/v1/nothing")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "not_found")
    wrong = api.delete("/v1/load-lists/check")
    assert (wrong.status_code, wrong.json()["error"]["code"]) == (405, "method_not_allowed")
    assert wrong.headers["Allow"] == "POST"


@pytest.mark.req("IN-01")
def test_a_too_large_body_is_refused_before_reading() -> None:
    small = Settings(env=Environment.TEST, max_body_bytes=1024)
    response = client(small).post("/v1/load-lists/check", content=b"x" * 2000,
                                  headers={"content-type": "application/json"})  # fmt: skip
    assert (response.status_code, response.json()["error"]["code"]) == (413, "payload_too_large")
    bad = client(small).post("/v1/load-lists/check", content=b"{}",
                             headers={"content-type": "application/json",
                                      "content-length": "abc"})  # fmt: skip
    assert bad.status_code == 400


@pytest.mark.req("IN-01", "PD-01")
def test_an_unexpected_error_hides_internals_and_logs_no_input(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(TEST)

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret@example.com")

    monkeypatch.setattr(logging.getLogger("tlo_api"), "propagate", True)
    with caplog.at_level(logging.INFO, logger="tlo_api"):
        response = client(app=app).get("/boom", headers={"X-Request-ID": "req-500"})
    body = response.json()["error"]
    assert (response.status_code, body["code"], body["request_id"]) == (
        500, "internal_error", "req-500")  # fmt: skip
    assert response.headers["X-Request-ID"] == "req-500"
    assert "secret" not in response.text
    error = next(r for r in caplog.records if r.getMessage() == "unhandled error")
    assert error.__dict__["error_type"] == "RuntimeError"
    assert "secret" not in caplog.text
    request = next(r for r in caplog.records if r.name == "tlo_api.requests")
    assert request.__dict__["status"] == 500


@pytest.mark.req("IN-01")
def test_a_slow_request_times_out_and_its_async_work_is_cancelled() -> None:
    app = create_app(Settings(env=Environment.TEST, request_timeout_s=0.05))
    finished: list[bool] = []

    @app.get("/slow")
    async def slow() -> dict[str, str]:
        await asyncio.sleep(1)
        finished.append(True)
        return {"done": "yes"}

    response = client(app=app).get("/slow")
    assert (response.status_code, response.json()["error"]["code"]) == (504, "timeout")
    assert response.headers["X-Request-ID"]
    assert finished == []


@pytest.mark.req("PD-01")
def test_no_answer_may_be_kept_in_a_cache() -> None:
    api = client()
    for path in ("/health", "/v1/catalogue", "/nowhere"):  # answered, refused, unknown
        assert api.get(path).headers.get_list("cache-control") == ["no-store"]


def test_the_request_identifier_is_kept_when_safe_and_generated_otherwise() -> None:
    api = client()
    kept = api.get("/health", headers={"X-Request-ID": "abc-123"})
    assert kept.headers["X-Request-ID"] == "abc-123"
    replaced = api.get("/health", headers={"X-Request-ID": "bad id\nwith newline"})
    assert replaced.headers["X-Request-ID"] != "bad id\nwith newline"
    assert len(replaced.headers["X-Request-ID"]) == 32


@pytest.mark.req("PD-01")
def test_request_logs_are_json_without_query_or_body() -> None:
    record = logging.LogRecord("tlo_api.requests", logging.INFO, __file__, 1, "request", None,
                               None)  # fmt: skip
    record.request_id, record.method, record.path = "r1", "POST", "/v1/load-lists/check"
    record.status, record.duration_ms = 200, 1.5
    line = json.loads(JsonFormatter().format(record))
    assert line["path"] == "/v1/load-lists/check"
    assert set(line) == {"time", "level", "logger", "message", "request_id", "method", "path",
                         "status", "duration_ms"}  # fmt: skip


@pytest.mark.req("PD-01")
def test_the_request_log_has_the_path_without_its_query(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = client()
    monkeypatch.setattr(logging.getLogger("tlo_api"), "propagate", True)
    with caplog.at_level(logging.INFO, logger="tlo_api.requests"):
        api.get("/health?email=someone@example.com")
    record = next(r for r in caplog.records if r.name == "tlo_api.requests")
    assert record.__dict__["path"] == "/health"
    assert "example.com" not in caplog.text


# --- settings ----------------------------------------------------------------------------------


@pytest.mark.req("IN-01")
def test_settings_come_from_the_environment() -> None:
    settings = load_settings({"TLO_ENV": "production", "TLO_LOG_LEVEL": "WARNING",
                              "TLO_REQUEST_TIMEOUT_S": "12.5", "PATH": "/usr/bin"})  # fmt: skip
    assert settings == Settings(env=Environment.PRODUCTION, log_level=LogLevel.WARNING,
                                request_timeout_s=12.5)  # fmt: skip
    assert load_settings({}) == Settings()


INVALID = [{"TLO_REQUEST_TIMEOUT_S": "0"}, {"TLO_ENV": "staging"},
           {"TLO_MAX_BODY_BYTES": "lots"}, {"TLO_TYPO": "1"}]  # fmt: skip


@pytest.mark.req("IN-01")
@pytest.mark.parametrize("environ", INVALID)
def test_an_invalid_setting_stops_the_start_up(environ: dict[str, str]) -> None:
    with pytest.raises(SettingsError, match="invalid settings: TLO_"):
        load_settings(environ)


def test_the_openapi_schema_documents_the_error_shape() -> None:
    schema = create_app(TEST).openapi()
    responses = schema["paths"]["/v1/load-lists/check"]["post"]["responses"]
    assert responses["422"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/ErrorResponse")  # fmt: skip


def test_error_codes_and_paths_have_safe_fallbacks() -> None:
    from tlo_api.errors import _code, _path

    assert (_code(404), _code(418), _code(799)) == ("not_found", "i'm_a_teapot", "http_error")
    assert (_path(("body",)), _path(("query", "limit")), _path(())) == ("body", "query.limit",
                                                                        "body")  # fmt: skip


def test_an_api_error_keeps_its_status_code_and_details() -> None:
    from tlo_api.errors import ApiError, FieldError

    app = create_app(TEST)

    @app.get("/conflict")
    def conflict() -> None:
        taken = FieldError(path="id", message="taken", type="duplicate")
        raise ApiError(409, "conflict", "already exists", [taken])

    error = client(app=app).get("/conflict").json()["error"]
    assert (error["code"], error["details"][0]["path"]) == ("conflict", "id")


@pytest.mark.req("IN-01")
def test_a_chunked_body_is_counted_and_refused_past_the_limit() -> None:
    small = Settings(env=Environment.TEST, max_body_bytes=1024)

    def chunks():  # no Content-Length: sent chunked
        for _ in range(10):
            yield b" " * 500

    response = client(small).post("/v1/load-lists/check", content=chunks(),
                                  headers={"content-type": "application/json"})  # fmt: skip
    assert (response.status_code, response.json()["error"]["code"]) == (413, "payload_too_large")
    assert response.headers["X-Request-ID"]


@pytest.mark.req("IN-01")
def test_requests_beyond_the_concurrency_cap_get_503() -> None:
    from tlo_api.observability import RequestGuard

    sent: list[dict[str, object]] = []
    release = asyncio.Event()

    async def slow_app(scope: object, receive: object, send: object) -> None:
        await release.wait()

    guard = RequestGuard(slow_app, Settings(env=Environment.TEST, max_concurrent_requests=1))
    scope = {"type": "http", "method": "GET", "path": "/x", "headers": []}

    async def receive() -> dict[str, object]:
        return {"type": "http.request", "body": b""}

    async def send(message: dict[str, object]) -> None:
        sent.append(message)

    async def scenario() -> None:
        first = asyncio.create_task(guard(dict(scope), receive, send))
        await asyncio.sleep(0)
        await guard(dict(scope), receive, send)  # refused at once
        release.set()
        await first

    asyncio.run(scenario())
    start = next(m for m in sent if m["type"] == "http.response.start")
    assert start["status"] == 503
    assert (b"retry-after", b"1") in start["headers"]  # type: ignore[operator]
    assert guard.active == 0


def test_production_serves_no_interactive_docs() -> None:
    api = client(Settings(env=Environment.PRODUCTION))
    assert api.get("/docs").status_code == 404
    assert api.get("/openapi.json").status_code == 404
    assert api.get("/health").status_code == 200


def test_non_http_scopes_pass_through() -> None:
    from tlo_api.observability import RequestGuard

    seen: list[str] = []

    async def app(scope: dict[str, str], receive: object, send: object) -> None:
        seen.append(scope["type"])

    asyncio.run(RequestGuard(app, TEST)({"type": "lifespan"}, None, None))  # type: ignore[arg-type]
    assert seen == ["lifespan"]


def test_the_database_url_is_a_secret() -> None:
    url = "postgresql+psycopg://user:hunter2@db/tlo"
    settings = load_settings({"TLO_DATABASE_URL": url})
    assert settings.database_url is not None
    assert settings.database_url.get_secret_value() == url
    assert "hunter2" not in repr(settings)
