"""Tests for the public API v1 contract (plan step P2.19; IN-01; ADR-0052).

Acceptance criteria: a repeated POST with the same idempotency key returns the first result;
a contract test fails when a web feature has no public route (``tools/api/web_contract.py``,
tested in ``tools/api/tests``). Also: cursor pagination, the rate limit per API key and the
contract written into the OpenAPI schema.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import anyio
import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session
from starlette.types import Message, Receive, Scope, Send
from test_api_keys import DRUM, SCOPE_MAP, Clock, new_key
from test_auth import PASSWORD, TEST, bearer, sign_in
from tlo_api.auth.rate_limit import MAX_TRACKED, KeyRateLimiter
from tlo_api.contract import SCOPE_FIELD
from tlo_api.errors import ApiError
from tlo_api.idempotency import (
    CLAIM,
    KEY_PATTERN,
    PENDING,
    REPLAYED,
    Claim,
    IdempotencyMiddleware,
    Pending,
    fingerprint,
)
from tlo_api.main import create_app
from tlo_api.paging import DEPRECATED_SINCE, MAX_CURSOR, decode, encode, start
from tlo_api.settings import Environment, Settings

# --- without a database ------------------------------------------------------------------------

names = st.text(max_size=120)


@pytest.mark.req("IN-01")
@given(names, st.uuids())
def test_a_cursor_gives_back_its_sort_key(name: str, record_id: uuid.UUID) -> None:
    cursor = encode(name, record_id)
    assert decode(cursor) == (name, record_id)
    assert len(cursor) <= MAX_CURSOR  # every name of 120 characters fits (ADR-0052)


def test_the_longest_name_fits_the_cursor_limit() -> None:
    for character in ("€", "\U0001f69a", '"', "\\"):
        assert len(encode(character * 120, uuid.uuid4())) <= MAX_CURSOR


@pytest.mark.parametrize("cursor", ["", "x", "bm90IGpzb24", encode("a", uuid.UUID(int=1))[:-3],
                                    "WzEsMl0", "WyJhIiwibm8tdXVpZCJd", "%%%"])  # fmt: skip
def test_anything_else_is_refused_as_a_cursor(cursor: str) -> None:
    with pytest.raises(ApiError) as refused:
        decode(cursor)
    assert refused.value.status == 422
    assert refused.value.details[0].path == "query.cursor"


def test_cursor_and_offset_exclude_each_other() -> None:
    cursor = encode("a", uuid.UUID(int=1))
    assert start(cursor, None) == (("a", uuid.UUID(int=1)), 0)
    assert start(None, 5) == (None, 5)
    assert start(None, None) == (None, 0)
    with pytest.raises(ApiError) as refused:
        start(cursor, 0)
    assert refused.value.details[0].path == "query.offset"


@pytest.mark.req("IN-01")
@given(st.integers(min_value=1, max_value=50), st.lists(st.floats(0, 5), max_size=200))
def test_a_key_never_exceeds_its_rate(rate: int, gaps: list[float]) -> None:
    # Over any run, accepted requests <= the burst plus what the elapsed time refilled.
    now = [0.0]
    limiter = KeyRateLimiter(rate, clock=lambda: now[0])
    accepted = 0
    for gap in gaps:
        now[0] += gap
        if limiter.take("k") == 0:
            accepted += 1
    assert accepted <= rate + now[0] * rate / 60 + 1e-9


def test_a_refused_request_tells_how_long_to_wait() -> None:
    now = [0.0]
    limiter = KeyRateLimiter(60, clock=lambda: now[0])  # one request a second
    assert all(limiter.take("a") == 0 for _ in range(60))
    wait = limiter.take("a")
    assert wait == pytest.approx(1.0)
    assert KeyRateLimiter.retry_after(wait) == "1"
    assert KeyRateLimiter.retry_after(0.01) == "1"
    assert limiter.take("b") == 0  # each key has its own bucket
    now[0] += 1.0
    assert limiter.take("a") == 0
    with pytest.raises(ValueError, match="at least 1"):
        KeyRateLimiter(0)


def test_idle_buckets_are_forgotten() -> None:
    now = [0.0]
    limiter = KeyRateLimiter(10, clock=lambda: now[0])
    for i in range(MAX_TRACKED):
        limiter.take(str(i))
    now[0] += 60.0  # every bucket is full again
    limiter.take("new")
    assert len(limiter._buckets) == 1


@given(st.text(alphabet=st.characters(min_codepoint=0x21, max_codepoint=0x7E), min_size=1,
               max_size=255))  # fmt: skip
def test_visible_ascii_keys_are_accepted(key: str) -> None:
    assert KEY_PATTERN.fullmatch(key)


@pytest.mark.parametrize("key", ["", "with space", "ä", "x" * 256, "tab\there"])
def test_other_keys_are_refused(key: str) -> None:
    assert not KEY_PATTERN.fullmatch(key)


@given(st.binary(max_size=64), st.binary(max_size=64))
def test_the_fingerprint_separates_requests(first: bytes, second: bytes) -> None:
    one = fingerprint("POST", "/v1/a", b"", "application/json", first)
    two = fingerprint("POST", "/v1/a", b"", "application/json", second)
    assert (one == two) == (first == second)
    # Parts are length-prefixed: moving a character between path and query changes it.
    assert fingerprint("POST", "/v1/ab", b"", "", first) != fingerprint(
        "POST", "/v1/a", b"b", "", first
    )


class FakeStore:
    """Records what the middleware settles, without a database."""

    max_stored_bytes = 10

    def __init__(self) -> None:
        self.completed: list[tuple[int, list[tuple[str, str]], bytes | None]] = []
        self.released: list[Claim] = []
        self.unknowns: list[Claim] = []

    def complete(self, claim: Claim, status: int, headers: list[tuple[str, str]],
                 body: bytes | None) -> None:  # fmt: skip
        self.completed.append((status, headers, body))

    def release(self, claim: Claim) -> None:
        self.released.append(claim)

    def unknown(self, claim: Claim) -> None:
        self.unknowns.append(claim)


def run(store: FakeStore, status: int, body: bytes, headers: list[tuple[bytes, bytes]],
        *, claim: bool = True, fail: bool = False, hang: bool = False,
        leave: bool = False) -> tuple[list[Message], Scope]:  # fmt: skip
    """Send one request through the middleware to an app that answers ``status``."""
    seen: dict[str, Any] = {}

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        seen["request"] = await receive()
        if claim:
            scope["state"][CLAIM] = Claim(uuid.uuid4(), "user:x", uuid.uuid4(), uuid.uuid4())
        if fail:
            raise RuntimeError("route failed")
        if hang:
            await anyio.sleep(10)  # past the timeout below
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json")]})  # fmt: skip
        await send({"type": "http.response.body", "body": body})

    messages: list[Message] = []
    request = [{"type": "http.request", "body": b'{"a"', "more_body": True},
               {"type": "http.disconnect"} if leave else
               {"type": "http.request", "body": b": 1}", "more_body": False}]  # fmt: skip

    async def receive() -> Message:
        return request.pop(0)

    async def send(message: Message) -> None:
        messages.append(message)

    scope: Scope = {"type": "http", "method": "POST", "path": "/v1/x", "query_string": b"",
                    "headers": headers, "state": {"request_id": "r1"}}  # fmt: skip
    middleware = IdempotencyMiddleware(app, store)  # type: ignore[arg-type]

    async def serve() -> None:
        with anyio.move_on_after(0.2):  # what the request guard's timeout does
            await middleware(scope, receive, send)

    try:
        anyio.run(serve)
    except RuntimeError:
        assert fail
    if "request" in seen and PENDING in scope["state"]:
        assert seen["request"]["body"] == b'{"a": 1}'  # the whole body, read once
    return messages, scope


KEY = [(b"idempotency-key", b"k-1")]

#: The POST routes that answer a repeated Idempotency-Key once: those that create or change
#: records. Never the account and key routes (their answers hold secrets, their bodies
#: credentials), never the computations that store nothing (ADR-0052).
IDEMPOTENT = frozenset({
    ("POST", "/v1/vehicles"), ("POST", "/v1/vehicles/from-catalogue"),
    ("POST", "/v1/vehicles/{vehicle_id}/archive"), ("POST", "/v1/articles"),
    ("POST", "/v1/articles/{article_id}/archive"), ("POST", "/v1/load-lists"),
    ("POST", "/v1/plans"), ("POST", "/v1/plans/{plan_id}/recompute"),
    ("POST", "/v1/plans/{plan_id}/items"), ("POST", "/v1/customers"),
    ("POST", "/v1/splits"),
    ("POST", "/v1/variants"),
})  # fmt: skip


@pytest.mark.req("IN-01")
def test_the_middleware_keeps_a_successful_answer() -> None:
    store = FakeStore()
    _, scope = run(store, 201, b'{"id":1}', KEY)
    assert store.completed == [(201, [("content-type", "application/json")], b'{"id":1}')]
    pending = scope["state"][PENDING]
    assert isinstance(pending, Pending)
    assert pending.fingerprint == fingerprint("POST", "/v1/x", b"", "", b'{"a": 1}')


def test_a_refusal_frees_the_key() -> None:
    store = FakeStore()
    run(store, 422, b"{}", KEY)
    run(store, 503, b"{}", KEY)  # the plan queue was full: nothing ran
    assert len(store.released) == 2
    assert not store.completed
    assert not store.unknowns


@pytest.mark.req("IN-01")
def test_an_unknown_outcome_is_never_run_again() -> None:
    # The route may have committed before it failed or timed out: never released (ADR-0052).
    store = FakeStore()
    run(store, 500, b"{}", KEY)
    run(store, 201, b"x", KEY, fail=True)
    run(store, 201, b"x", KEY, hang=True)  # cancelled by the timeout, settled while shielded
    assert len(store.unknowns) == 3
    assert not store.released
    assert not store.completed


def test_a_large_answer_is_kept_without_its_body() -> None:
    store = FakeStore()
    run(store, 200, b"0123456789-too-long", KEY)
    assert store.completed[-1][2] is None


def test_a_client_gone_before_its_body_ends_reaches_no_route() -> None:
    store = FakeStore()
    messages, scope = run(store, 201, b"{}", KEY, leave=True)
    assert messages == []
    assert PENDING not in scope["state"]


def test_the_middleware_ignores_requests_without_a_key_or_claim() -> None:
    store = FakeStore()
    _, scope = run(store, 201, b"{}", [], claim=False)
    assert PENDING not in scope["state"]
    run(store, 201, b"{}", KEY, claim=False)  # a public route: nothing to settle
    assert not store.completed
    assert not store.released
    assert not store.unknowns


@pytest.mark.parametrize("headers", [[(b"idempotency-key", b"bad key")],
                                     [*KEY, (b"idempotency-key", b"k-2")]])  # fmt: skip
def test_an_invalid_key_header_gets_400(headers: list[tuple[bytes, bytes]]) -> None:
    store = FakeStore()
    messages, _ = run(store, 201, b"{}", headers)
    assert messages[0]["status"] == 400
    body = json.loads(messages[1]["body"])
    assert body["error"]["code"] == "bad_request"
    assert body["error"]["request_id"] == "r1"


@pytest.mark.req("IN-01")
def test_the_schema_states_the_contract() -> None:
    schema = create_app(TEST).openapi()
    scopes = {(m.upper(), p): op.get(SCOPE_FIELD) for p, ops in schema["paths"].items()
              for m, op in ops.items()}  # fmt: skip
    assert {k: v for k, v in scopes.items() if v} == {k: v for k, v in SCOPE_MAP.items() if v}
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            refs = [p.get("$ref") for p in operation.get("parameters", [])]
            expected = (method.upper(), path) in IDEMPOTENT
            assert ("#/components/parameters/IdempotencyKey" in refs) == expected, path
    paged = {
        p
        for p, ops in schema["paths"].items()
        if any(q.get("name") == "cursor" for q in ops.get("get", {}).get("parameters", []))
    }
    assert paged == {
        "/v1/sites",
        "/v1/vehicles",
        "/v1/articles",
        "/v1/load-lists",
        "/v1/plans",
        "/v1/customers",
    }
    for path in paged:
        get = schema["paths"][path]["get"]
        assert set(get["responses"]["200"]["headers"]) == {"Link", "Deprecation"}
        offset = next(q for q in get["parameters"] if q["name"] == "offset")
        assert offset["deprecated"] is True
    assert "Idempotency" in schema["info"]["description"]


def test_the_purge_keeps_running_after_a_failure(caplog: pytest.LogCaptureFixture) -> None:
    from tlo_api.main import purge_idempotency

    calls: list[int] = []

    class Flaky:
        def purge(self) -> int:
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("secret detail")
            return 2

    async def main() -> None:
        with anyio.move_on_after(0.3):
            await purge_idempotency(Flaky(), every_s=0.05)  # type: ignore[arg-type]

    anyio.run(main)
    assert len(calls) >= 3
    failed = [r for r in caplog.records if r.getMessage() == "idempotency purge failed"]
    assert len(failed) == 1
    assert getattr(failed[0], "error_type", None) == "RuntimeError"
    assert "secret detail" not in caplog.text


# --- with a database ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def engines() -> Iterator[tuple[Engine, Engine]]:
    from db_support import app_engine, owner_url
    from tlo_api.db.migrate import downgrade, upgrade
    from tlo_api.db.session import make_engine

    url = owner_url()
    downgrade(url)
    upgrade(url)
    owner = make_engine(url)
    api = app_engine(owner, url)
    yield owner, api
    api.dispose()
    owner.dispose()


Setup = tuple[Engine, TestClient, uuid.UUID, dict[str, str], Clock]


@pytest.fixture
def setup(engines: tuple[Engine, Engine]) -> Setup:
    from tlo_api.auth.admin import create_tenant

    owner, api = engines
    tenant = create_tenant(owner, "Acme", "admin", PASSWORD)
    settings = Settings(env=Environment.TEST, max_concurrent_logins=64, login_rate_per_min=1000,
                        api_key_rate_per_min=5)  # fmt: skip
    app = create_app(settings, engine=api)
    clock = Clock()
    app.state.auth.keys.clock = clock
    app.state.idempotency.clock = clock
    client = TestClient(app, raise_server_exceptions=False)
    admin = bearer(sign_in(client, tenant).json()["token"])
    return owner, client, tenant, admin, clock


def article(reference: str) -> dict[str, Any]:
    return {**DRUM, "reference": reference}


def articles(owner: Engine, tenant: uuid.UUID) -> int:
    with Session(owner) as session:
        query = text("SELECT count(*) FROM articles WHERE tenant_id = :t")
        return int(session.execute(query, {"t": tenant}).scalar_one())


@pytest.mark.req("IN-01")
def test_a_repeated_post_with_the_same_key_returns_the_first_result(setup: Setup) -> None:
    owner, client, tenant, admin, _ = setup
    headers = {**admin, "Idempotency-Key": "order-4711"}
    first = client.post("/v1/articles", headers=headers, json=article("A-1"))
    again = client.post("/v1/articles", headers=headers, json=article("A-1"))
    assert first.status_code == again.status_code == 201
    assert again.json() == first.json()
    assert again.headers[REPLAYED] == "true"
    assert REPLAYED not in first.headers
    assert again.headers["content-type"] == first.headers["content-type"]
    assert articles(owner, tenant) == 1
    other = client.post("/v1/articles", headers=headers, json=article("A-2"))
    assert other.status_code == 422
    assert other.json()["error"]["code"] == "idempotency_key_reused"
    plain = client.post("/v1/articles", headers=admin, json=article("A-1"))
    assert plain.status_code == 201
    assert articles(owner, tenant) == 2


@pytest.mark.req("IN-01")
def test_keys_belong_to_one_caller_and_expire(setup: Setup) -> None:
    owner, client, tenant, admin, clock = setup
    machine = bearer(new_key(client, admin, "articles:write")["token"])
    body = article("B-1")
    one = client.post("/v1/articles", headers={**admin, "Idempotency-Key": "k"}, json=body)
    two = client.post("/v1/articles", headers={**machine, "Idempotency-Key": "k"}, json=body)
    assert one.status_code == two.status_code == 201
    assert one.json() != two.json()
    clock.now += timedelta(hours=24, seconds=1)
    three = client.post("/v1/articles", headers={**admin, "Idempotency-Key": "k"}, json=body)
    assert three.status_code == 201
    assert REPLAYED not in three.headers
    assert articles(owner, tenant) == 3
    with Session(owner) as session:
        stored = session.execute(text(
            "SELECT caller, key_hash FROM idempotency_records WHERE tenant_id = :t"),
            {"t": tenant}).all()  # fmt: skip
    # The expired record was taken over; no key is stored in clear.
    assert len(stored) == 2
    assert {len(k) for _, k in stored} == {64}


@pytest.mark.req("IN-01")
def test_a_failed_request_frees_its_key(setup: Setup) -> None:
    owner, client, tenant, admin, _ = setup
    headers = {**admin, "Idempotency-Key": "retry-me"}
    invalid = client.post("/v1/articles", headers=headers, json={**DRUM, "gross_mass_kg": -1})
    assert invalid.status_code == 422
    valid = client.post("/v1/articles", headers=headers, json=article("C-1"))
    assert valid.status_code == 201
    assert articles(owner, tenant) == 1


def held(client: TestClient, admin: dict[str, str], key: str, body: bytes) -> Any:
    """Claim ``key`` for the admin directly, as a request still running would."""
    app: Any = client.app
    principal = app.state.auth.authenticate(admin["Authorization"].removeprefix("Bearer "))
    pending = Pending(
        hashlib.sha256(key.encode()).hexdigest(),
        fingerprint("POST", "/v1/articles", b"", "application/json", body),
    )
    return app.state.idempotency.claim(principal, pending)


def test_a_running_or_abandoned_claim_never_runs_twice(setup: Setup) -> None:
    owner, client, tenant, admin, clock = setup
    body = json.dumps(article("D-1")).encode()
    held(client, admin, "busy", body)
    headers = {**admin, "Idempotency-Key": "busy", "Content-Type": "application/json"}
    busy = client.post("/v1/articles", headers=headers, content=body)
    assert busy.status_code == 409
    assert busy.headers["retry-after"] == "1"
    assert busy.json()["error"]["code"] == "idempotency_key_in_use"
    clock.now += timedelta(seconds=TEST.request_timeout_s + 31)  # its process stopped
    stopped = client.post("/v1/articles", headers=headers, content=body)
    assert stopped.status_code == 409
    assert stopped.json()["error"]["code"] == "idempotency_outcome_unknown"
    assert articles(owner, tenant) == 0


@pytest.mark.req("IN-01")
def test_an_unknown_outcome_is_answered_409(setup: Setup) -> None:
    owner, client, tenant, admin, _ = setup
    app: Any = client.app
    body = json.dumps(article("U-1")).encode()
    app.state.idempotency.unknown(held(client, admin, "lost", body))
    headers = {**admin, "Idempotency-Key": "lost", "Content-Type": "application/json"}
    answer = client.post("/v1/articles", headers=headers, content=body)
    assert answer.status_code == 409
    assert answer.json()["error"]["code"] == "idempotency_outcome_unknown"
    assert articles(owner, tenant) == 0


def test_a_late_request_cannot_settle_a_newer_claim(setup: Setup) -> None:
    _owner, client, _tenant, admin, clock = setup
    app: Any = client.app
    store = app.state.idempotency
    body = json.dumps(article("L-1")).encode()
    old = held(client, admin, "late", body)
    clock.now += timedelta(hours=25)  # expired: the next request takes the record over
    new = held(client, admin, "late", body)
    assert new.record_id == old.record_id
    assert new.token != old.token
    store.release(old)
    store.unknown(old)
    store.complete(old, 201, [], b"old")
    store.complete(new, 201, [("content-type", "application/json")], b'{"id": "new"}')
    headers = {**admin, "Idempotency-Key": "late", "Content-Type": "application/json"}
    replay = client.post("/v1/articles", headers=headers, content=body)
    assert replay.status_code == 201
    assert replay.json() == {"id": "new"}


def test_expired_answers_are_purged_for_every_tenant(setup: Setup) -> None:
    owner, client, tenant, admin, clock = setup
    app: Any = client.app
    clock.now -= timedelta(hours=25)  # stored a day ago: expired by the database clock
    client.post("/v1/articles", headers={**admin, "Idempotency-Key": "old"}, json=article("G-1"))
    clock.now += timedelta(hours=25)
    client.post("/v1/articles", headers={**admin, "Idempotency-Key": "new"}, json=article("G-2"))
    assert app.state.idempotency.purge() >= 1
    with Session(owner) as session:
        left = session.execute(text("SELECT count(*) FROM idempotency_records WHERE "
                                    "expires_at <= now()")).scalar()  # fmt: skip
        kept = session.execute(text("SELECT count(*) FROM idempotency_records WHERE "
                                    "tenant_id = :t"), {"t": tenant}).scalar()  # fmt: skip
    assert left == 0
    assert kept == 1


def test_live_keys_per_caller_are_bounded(setup: Setup) -> None:
    _, client, _, admin, _ = setup
    app: Any = client.app
    app.state.idempotency.max_live = 2
    answers = [client.post("/v1/articles", headers={**admin, "Idempotency-Key": f"q{i}"},
                           json=article(f"Q-{i}")) for i in range(3)]  # fmt: skip
    assert [a.status_code for a in answers] == [201, 201, 429]
    assert client.post("/v1/articles", headers=admin, json=article("Q-9")).status_code == 201


@pytest.mark.req("IN-01")
def test_secrets_and_computations_are_never_stored(setup: Setup) -> None:
    owner, client, tenant, admin, _ = setup
    headers = {**admin, "Idempotency-Key": "same"}
    first = client.post("/v1/api-keys", headers=headers,
                        json={"name": "ERP", "scopes": ["articles:read"]})  # fmt: skip
    second = client.post("/v1/api-keys", headers=headers,
                         json={"name": "ERP", "scopes": ["articles:read"]})  # fmt: skip
    assert first.status_code == second.status_code == 201
    assert first.json()["token"] != second.json()["token"]
    with Session(owner) as session:
        stored = session.execute(text("SELECT count(*) FROM idempotency_records WHERE "
                                      "tenant_id = :t"), {"t": tenant}).scalar()  # fmt: skip
    assert stored == 0


def test_an_answer_too_large_to_keep_is_not_replayed(setup: Setup) -> None:
    owner, client, tenant, admin, _ = setup
    app: Any = client.app
    app.state.idempotency.max_stored_bytes = 10
    headers = {**admin, "Idempotency-Key": "big"}
    assert client.post("/v1/articles", headers=headers, json=article("E-1")).status_code == 201
    again = client.post("/v1/articles", headers=headers, json=article("E-1"))
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "idempotency_result_unavailable"
    assert articles(owner, tenant) == 1


def test_records_stay_in_their_tenant(setup: Setup, engines: tuple[Engine, Engine]) -> None:
    from tlo_api.auth.admin import create_tenant
    from tlo_api.db.session import tenant_session

    owner, client, tenant, admin, _ = setup
    client.post("/v1/articles", headers={**admin, "Idempotency-Key": "t"}, json=article("F-1"))
    other = create_tenant(owner, "Other", "admin", PASSWORD)
    with tenant_session(engines[1], other, "user:x") as session:
        assert session.execute(text("SELECT count(*) FROM idempotency_records")).scalar() == 0
    with tenant_session(engines[1], tenant, "user:x") as session:
        assert session.execute(text("SELECT count(*) FROM idempotency_records")).scalar() == 1


@pytest.mark.req("IN-01")
def test_cursor_pages_list_every_record_once(setup: Setup) -> None:
    _, client, _, admin, _ = setup
    for reference in ("P-3", "P-1", "P-5", "P-2", "P-4"):
        assert client.post("/v1/articles", headers=admin, json=article(reference)).is_success
    seen, url = [], "/v1/articles?limit=2"
    while url:
        answer = client.get(url, headers=admin)
        assert answer.status_code == 200
        assert "deprecation" not in answer.headers
        seen += [a["article"]["reference"] for a in answer.json()]
        if seen == ["P-1", "P-2"]:  # a record added before the cursor moves nothing
            client.post("/v1/articles", headers=admin, json=article("P-0"))
        link = answer.headers.get("link")
        url = link[1 : link.index(">")] if link else ""
    assert seen == ["P-1", "P-2", "P-3", "P-4", "P-5"]
    old = client.get("/v1/articles?limit=2&offset=2", headers=admin)
    assert old.headers["deprecation"] == DEPRECATED_SINCE
    assert [a["article"]["reference"] for a in old.json()] == ["P-2", "P-3"]
    both = client.get(f"/v1/articles?offset=0&cursor={encode('a', uuid.uuid4())}", headers=admin)
    assert both.status_code == 422
    for path in ("/v1/sites", "/v1/plans"):
        assert client.get(f"{path}?limit=1", headers=admin).status_code == 200, path


def follow(client: TestClient, headers: dict[str, str], url: str) -> list[Any]:
    """Every record of a list, page after page through ``Link: rel="next"``."""
    found: list[Any] = []
    while url:
        answer = client.get(url, headers=headers)
        assert answer.status_code == 200, answer.text
        found += answer.json()
        link = answer.headers.get("link")
        url = link[1 : link.index(">")] if link else ""
    return found


@pytest.mark.req("IN-01")
def test_vehicles_and_load_lists_page_with_long_names(setup: Setup) -> None:
    from test_load_lists import CSV

    # Defined here: the engine's tests also have a module named test_fleet, which a full run
    # may import first.
    container = {"kind": "container", "body_type": "container",
                 "interior": {"length_cm": 589, "width_cm": 235, "height_cm": 236},
                 "openings": [{"wall": "rear", "width_cm": 224, "height_cm": 226}],
                 "weights": {"gross_vehicle_weight_kg": 23930, "tare_kg": 2230,
                             "payload_kg": 21700}}  # fmt: skip
    _, client, _, admin, _ = setup
    names = ["€" * 120, "\U0001f69a" * 120, "Van A", "Van B"]
    for name in names:
        made = client.post(
            "/v1/vehicles", headers=admin, json={"vehicle": {**container, "name": name}}
        )
        assert made.status_code == 201, made.text
    load_list = client.post("/v1/load-lists/import", content=CSV, headers={
        **admin, "content-type": "text/csv"}).json()["load_list"]  # fmt: skip
    for name in names:
        saved = client.post("/v1/load-lists", headers=admin, json={**load_list, "name": name})
        assert saved.status_code == 201, saved.text
    vehicles = follow(client, admin, "/v1/vehicles?limit=1")
    lists = follow(client, admin, "/v1/load-lists?limit=1")
    assert sorted(v["vehicle"]["name"] for v in vehicles) == sorted(names)
    assert len({v["id"] for v in vehicles}) == len(names)
    assert sorted(entry["name"] for entry in lists) == sorted(names)


@pytest.mark.req("IN-01")
def test_an_api_key_is_held_to_its_rate(setup: Setup) -> None:
    _, client, _, admin, _ = setup
    machine = bearer(new_key(client, admin, "articles:read")["token"])
    answers = [client.get("/v1/articles", headers=machine) for _ in range(6)]
    assert [a.status_code for a in answers] == [200] * 5 + [429]
    assert answers[-1].json()["error"]["code"] == "too_many_requests"
    assert int(answers[-1].headers["retry-after"]) >= 1
    # People are not held to the key rate.
    assert all(client.get("/v1/articles", headers=admin).status_code == 200 for _ in range(6))
