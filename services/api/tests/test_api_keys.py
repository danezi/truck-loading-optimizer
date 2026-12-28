"""Tests for API keys of machine clients (plan step P2.18; IN-01, SE-02, SE-05; ADR-0051).

Acceptance criteria: a key reaches only its tenant and its scopes; a revoked or expired key is
refused; the key is never stored or logged in clear; property tests on scope checks.
"""

from __future__ import annotations

import logging
import re
import secrets
import tomllib
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session
from test_auth import PASSWORD, TEST, api_routes, bearer, sign_in
from tlo_api.auth.api_keys import KEY_PREFIX, MAX_ACTIVE, is_api_key, parse_key
from tlo_api.auth.deps import Requires
from tlo_api.auth.errors import AuthError
from tlo_api.auth.principal import KEY_ROLES, Grant, Principal, PrincipalKind, Role, Scope, allows
from tlo_api.main import create_app
from tlo_api.settings import Environment, Settings

ROOT = Path(__file__).resolve().parents[3]

#: Every route and the scope that opens it to API keys; ``None``: closed to keys. Opening a
#: route to keys must be a visible change in review (ADR-0051).
SCOPE_MAP: dict[tuple[str, str], str | None] = {
    ("POST", "/v1/load-lists/check"): "load_lists:write",
    ("POST", "/v1/auth/logout"): None,
    ("GET", "/v1/auth/me"): None,
    ("POST", "/v1/users"): None,
    ("POST", "/v1/api-keys"): None,
    ("GET", "/v1/api-keys"): None,
    ("POST", "/v1/api-keys/{key_id}/rotate"): None,
    ("POST", "/v1/api-keys/{key_id}/revoke"): None,
    ("GET", "/v1/auth/oidc/config"): None,
    ("PUT", "/v1/auth/oidc/config"): None,
    ("DELETE", "/v1/auth/oidc/config"): None,
    ("GET", "/v1/auth/saml/config"): None,
    ("PUT", "/v1/auth/saml/config"): None,
    ("DELETE", "/v1/auth/saml/config"): None,
    ("POST", "/v1/webhooks"): None,
    ("GET", "/v1/webhooks"): None,
    ("POST", "/v1/webhooks/{subscription_id}/rotate-secret"): None,
    ("POST", "/v1/webhooks/{subscription_id}/disable"): None,
    ("GET", "/v1/webhooks/{subscription_id}/deliveries"): None,
    ("POST", "/v1/webhooks/deliveries/{delivery_id}/resend"): None,
    ("GET", "/v1/catalogue"): "fleet:read",
    ("GET", "/v1/sites"): "fleet:read",
    ("GET", "/v1/vehicles"): "fleet:read",
    ("POST", "/v1/vehicles"): "fleet:write",
    ("POST", "/v1/vehicles/from-catalogue"): "fleet:write",
    ("GET", "/v1/vehicles/{vehicle_id}"): "fleet:read",
    ("PUT", "/v1/vehicles/{vehicle_id}"): "fleet:write",
    ("POST", "/v1/vehicles/{vehicle_id}/archive"): "fleet:write",
    ("GET", "/v1/articles"): "articles:read",
    ("POST", "/v1/articles"): "articles:write",
    ("GET", "/v1/articles/{article_id}"): "articles:read",
    ("PUT", "/v1/articles/{article_id}"): "articles:write",
    ("POST", "/v1/articles/{article_id}/archive"): "articles:write",
    ("GET", "/v1/items"): "load_lists:read",
    ("POST", "/v1/load-lists/complete"): "load_lists:write",
    ("POST", "/v1/load-lists/import"): "load_lists:write",
    ("POST", "/v1/load-lists"): "load_lists:write",
    ("GET", "/v1/load-lists"): "load_lists:read",
    ("GET", "/v1/load-lists/{list_id}"): "load_lists:read",
    ("PUT", "/v1/load-lists/{list_id}"): "load_lists:write",
    ("PUT", "/v1/load-lists/{list_id}/customer"): "load_lists:write",
    ("GET", "/v1/customers"): "customers:read",
    ("GET", "/v1/customers/{customer_id}"): "customers:read",
    ("POST", "/v1/customers"): "customers:write",
    ("PUT", "/v1/customers/{customer_id}"): "customers:write",
    ("GET", "/v1/load-lists/{list_id}/export.csv"): "load_lists:read",
    ("POST", "/v1/plans"): "plans:write",
    ("GET", "/v1/plans"): "plans:read",
    ("GET", "/v1/plans/{plan_id}"): "plans:read",
    ("GET", "/v1/plans/{plan_id}/free-spaces"): "plans:read",
    ("GET", "/v1/plans/{plan_id}/document.pdf"): "plans:read",
    ("POST", "/v1/plans/{plan_id}/recompute"): "plans:write",
    ("POST", "/v1/plans/{plan_id}/suggestions"): "plans:write",
    ("POST", "/v1/plans/{plan_id}/items"): "plans:write",
    ("POST", "/v1/plans/{plan_id}/what-fits"): "plans:write",
    ("POST", "/v1/plans/{plan_id}/minimal-changes"): "plans:write",
    ("POST", "/v1/rental"): "plans:write",
    ("POST", "/v1/splits"): "plans:write",
    ("POST", "/v1/variants"): "plans:write",
    ("GET", "/v1/plan-jobs/{job_id}"): "plans:read",
    ("GET", "/v1/ai/status"): None,
    ("POST", "/v1/assistant/messages"): None,
}


def guards(dependant: Any) -> list[Requires]:
    """Every :class:`Requires` a route depends on, also through nested dependencies."""
    found: list[Requires] = []
    for sub in dependant.dependencies:
        if isinstance(sub.call, Requires):
            found.append(sub.call)
        found.extend(guards(sub))
    return found


def route_guards() -> dict[tuple[str, str], Requires]:
    """The role and scope guard of every guarded route of the application."""
    result: dict[tuple[str, str], Requires] = {}
    for route, _ in api_routes(create_app(TEST).routes):
        found = guards(route.dependant)
        for method in route.methods:
            if found:
                assert len(found) == 1, f"{method} {route.path} has several guards"
                result[(method, route.path)] = found[0]
    return result


# --- without a database ------------------------------------------------------------------------

roles_st = st.frozensets(st.sampled_from(list(Role)), min_size=1)
scopes_st = st.frozensets(st.sampled_from(list(Scope)))
route_scope_st = st.none() | st.sampled_from(list(Scope))


def key(scopes: frozenset[Scope]) -> Principal:
    return Principal(uuid.uuid4(), uuid.uuid4(), KEY_ROLES, PrincipalKind.KEY, scopes)


def account(roles: frozenset[Role]) -> Principal:
    return Principal(
        uuid.uuid4(), uuid.uuid4(), frozenset(Grant(r) for r in roles), PrincipalKind.USER
    )


@pytest.mark.req("SE-02")
@pytest.mark.req("IN-01")
@given(roles=roles_st, held=scopes_st, needed=route_scope_st, tenant_wide=st.booleans())
def test_a_key_passes_only_with_the_route_scope_and_the_role(
    roles: frozenset[Role], held: frozenset[Scope], needed: Scope | None, tenant_wide: bool
) -> None:
    principal = key(held)
    expected = (needed is not None and needed in held
                and principal.has(roles, tenant_wide=tenant_wide))  # fmt: skip
    assert allows(principal, roles, tenant_wide=tenant_wide, scope=needed) is expected


@pytest.mark.req("SE-02")
@given(roles=roles_st, held=scopes_st, extra=scopes_st, needed=route_scope_st)
def test_more_scopes_never_take_access_away(
    roles: frozenset[Role], held: frozenset[Scope], extra: frozenset[Scope], needed: Scope | None
) -> None:
    if allows(key(held), roles, scope=needed):
        assert allows(key(held | extra), roles, scope=needed)
    if not allows(key(held | extra), roles, scope=needed):
        assert not allows(key(held), roles, scope=needed)


@pytest.mark.req("SE-02")
@given(roles=roles_st, granted=roles_st, needed=route_scope_st, tenant_wide=st.booleans())
def test_accounts_ignore_scopes(
    roles: frozenset[Role], granted: frozenset[Role], needed: Scope | None, tenant_wide: bool
) -> None:
    principal = account(granted)
    assert allows(principal, roles, tenant_wide=tenant_wide, scope=needed) == principal.has(
        roles, tenant_wide=tenant_wide
    )


@pytest.mark.req("SE-02")
@given(held=scopes_st, needed=route_scope_st, tenant_wide=st.booleans())
def test_no_key_passes_an_administrator_route(
    held: frozenset[Scope], needed: Scope | None, tenant_wide: bool
) -> None:
    admin_only = frozenset({Role.ADMIN})
    assert not allows(key(held), admin_only, tenant_wide=tenant_wide, scope=needed)


@pytest.mark.req("SE-02")
@given(resource=st.sampled_from(["fleet", "articles", "load_lists", "plans"]),
       other=st.sampled_from(list(Scope)))  # fmt: skip
def test_a_read_scope_never_passes_a_write_or_foreign_route(resource: str, other: Scope) -> None:
    reader = key(frozenset({Scope(f"{resource}:read")}))
    roles = frozenset(Role)
    assert not allows(reader, roles, scope=Scope(f"{resource}:write"))
    assert allows(reader, roles, scope=other) is (other.value == f"{resource}:read")


@pytest.mark.req("SE-02")
@pytest.mark.req("IN-01")
def test_the_routes_open_to_keys_are_pinned() -> None:
    found = route_guards()
    assert {k: (g.scope.value if g.scope else None) for k, g in found.items()} == SCOPE_MAP
    for (method, path), guard in found.items():
        if method == "GET" and guard.scope is not None:
            assert guard.scope.value.endswith(":read"), path
        if path.startswith(("/v1/users", "/v1/api-keys", "/v1/auth/", "/v1/ai/", "/v1/assistant",
                            "/v1/webhooks")):  # fmt: skip
            assert guard.scope is None, path
        if guard.scope is not None:
            assert guard.roles - {Role.ADMIN}, f"{path} opens an administrator route to keys"
            # A key works as a planner or data manager only: a route for the people at the
            # dock (signatures, approvals) must never be opened to keys.
            assert guard.roles & {grant.role for grant in KEY_ROLES}, f"{path}: no key role"


def test_the_scope_list_is_the_same_everywhere() -> None:
    from importlib import import_module

    from tlo_api.db.models import SCOPES

    first = import_module("tlo_api.db.migrations.versions.0004_api_keys")
    latest = import_module("tlo_api.db.migrations.versions.0009_customers")
    assert set(SCOPES) == {s.value for s in Scope} == set(latest._NEW_SCOPES)
    assert set(first.SCOPES) == set(latest._OLD_SCOPES)
    assert {Grant(Role.PLANNER), Grant(Role.DATA_MANAGER)} == KEY_ROLES


@pytest.mark.req("SE-02")
@pytest.mark.req("SE-05")
@given(tenant=st.uuids(), key_id=st.uuids(), secret=st.text(
    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-",
    min_size=43, max_size=43))  # fmt: skip
def test_keys_parse_and_sessions_never_look_like_keys(
    tenant: uuid.UUID, key_id: uuid.UUID, secret: str
) -> None:
    token = f"{KEY_PREFIX}{tenant.hex}_{key_id.hex}_{secret}"
    assert parse_key(token) == (tenant, key_id)
    assert is_api_key(token)
    assert not is_api_key(f"{tenant}.{secret}")  # a session token
    for broken in (token[:-1], token + "x", token.upper(), f"{tenant}.{secret}", ""):
        with pytest.raises(AuthError):
            parse_key(broken)


@pytest.mark.req("SE-05")
@given(st.text(max_size=200))
def test_any_other_text_is_refused_as_a_key(text_: str) -> None:
    if re.fullmatch(r"tlo_key_[0-9a-f]{32}_[0-9a-f]{32}_[A-Za-z0-9_-]{43}", text_):
        return
    with pytest.raises(AuthError):
        parse_key(text_)


@pytest.mark.req("SE-02")
def test_the_secret_scanner_finds_a_leaked_key() -> None:
    config = tomllib.loads((ROOT / ".gitleaks.toml").read_text(encoding="utf-8"))
    assert config["extend"]["useDefault"] is True
    (rule,) = [r for r in config["rules"] if r["id"] == "tlo-api-key"]
    token = f"{KEY_PREFIX}{uuid.uuid4().hex}_{uuid.uuid4().hex}_{secrets.token_urlsafe(32)}"
    assert re.search(rule["regex"], f"export TLO_KEY={token}")
    assert rule["keywords"] == ["tlo_key_"]


def test_a_key_without_a_database_answers_503() -> None:
    api = TestClient(create_app(TEST), raise_server_exceptions=False)
    token = f"{KEY_PREFIX}{uuid.uuid4().hex}_{uuid.uuid4().hex}_{secrets.token_urlsafe(32)}"
    assert api.get("/v1/articles", headers=bearer(token)).status_code == 503


# --- with a database ---------------------------------------------------------------------------

DRUM: dict[str, Any] = {
    "reference": "UN1263", "designation": "Paint", "gross_mass_kg": 220,
    "shape": {"kind": "box", "size": {"length_cm": 60, "width_cm": 60, "height_cm": 90}},
    "packaging": {"type": "drum"},
    "dangerous_goods": {"un_number": "1263", "adr_class": "3", "packing_group": "II",
                        "net_quantity_kg": 200},
}  # fmt: skip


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


class Clock:
    """A clock the test moves forward."""

    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


Setup = tuple[Engine, TestClient, uuid.UUID, dict[str, str], Clock]


@pytest.fixture
def setup(engines: tuple[Engine, Engine]) -> Setup:
    from tlo_api.auth.admin import create_tenant

    owner, api = engines
    tenant = create_tenant(owner, "Acme", "admin", PASSWORD)
    settings = Settings(env=Environment.TEST, max_concurrent_logins=64, login_rate_per_min=1000)
    app = create_app(settings, engine=api)
    clock = Clock()
    app.state.auth.keys.clock = clock
    client = TestClient(app, raise_server_exceptions=False)
    admin = bearer(sign_in(client, tenant).json()["token"])
    return owner, client, tenant, admin, clock


def wrong_secret(token: str) -> str:
    """The same key with its last character changed: always a different secret."""
    return token[:-1] + ("A" if token[-1] != "A" else "B")


def new_key(client: TestClient, admin: dict[str, str], *scopes: str, **extra: Any) -> Any:
    body = {"name": "WMS test", "scopes": list(scopes), **extra}
    answer = client.post("/v1/api-keys", headers=admin, json=body)
    assert answer.status_code == 201, answer.text
    return answer.json()


@pytest.mark.req("IN-01")
@pytest.mark.req("SE-02")
def test_a_key_reaches_only_its_scopes(setup: Setup) -> None:
    owner, client, tenant, admin, _ = setup
    created = new_key(client, admin, "articles:read", "articles:write")
    machine = bearer(created["token"])
    assert created["scopes"] == ["articles:read", "articles:write"]
    article = client.post("/v1/articles", headers=machine, json=DRUM)
    assert article.status_code == 201
    assert client.get("/v1/articles", headers=machine).status_code == 200
    for method, path in (("GET", "/v1/vehicles"), ("GET", "/v1/plans"), ("GET", "/v1/auth/me"),
                         ("GET", "/v1/api-keys"), ("POST", "/v1/assistant/messages")):  # fmt: skip
        refused = client.request(method, path, headers=machine, json={})
        assert refused.status_code == 403, path
        assert refused.json()["error"]["message"] == "this API key does not allow this"
    with Session(owner) as session:
        query = text(
            "SELECT actor FROM audit_entries WHERE tenant_id = :t AND table_name = 'articles'"
        )
        actors = session.execute(query, {"t": tenant}).scalars().all()
    assert actors == [f"key:{created['id']}"]


@pytest.mark.req("SE-05")
def test_a_key_never_reaches_another_tenant(setup: Setup, engines: tuple[Engine, Engine]) -> None:
    from tlo_api.auth.admin import create_tenant

    owner, client, tenant, admin, _ = setup
    other = create_tenant(owner, "Other", "admin", PASSWORD)
    theirs = bearer(sign_in(client, other).json()["token"])
    assert client.post("/v1/articles", headers=theirs, json=DRUM).status_code == 201
    token = new_key(client, admin, "articles:read")["token"]
    assert client.get("/v1/articles", headers=bearer(token)).json() == []
    forged = token.replace(tenant.hex, other.hex)
    assert client.get("/v1/articles", headers=bearer(forged)).status_code == 401
    their_key = new_key(client, theirs, "articles:read")
    assert client.post(f"/v1/api-keys/{their_key['id']}/revoke", headers=admin).status_code == 404


@pytest.mark.req("SE-02")
def test_revoked_expired_and_rotated_keys_are_refused(setup: Setup) -> None:
    _, client, _, admin, clock = setup
    first = new_key(client, admin, "fleet:read", expires_in_days=10)

    def status(token: str) -> int:
        return client.get("/v1/vehicles", headers=bearer(token)).status_code

    assert status(first["token"]) == 200
    assert status(wrong_secret(first["token"])) == 401  # the secret is checked, not only the id
    rotated = client.post(f"/v1/api-keys/{first['id']}/rotate", headers=admin,
                          json={"overlap_hours": 2}).json()  # fmt: skip
    assert rotated["rotated_from"] == first["id"]
    assert rotated["token"] != first["token"]
    twice = client.post(f"/v1/api-keys/{first['id']}/rotate", headers=admin)
    assert twice.status_code == 409  # a key has one successor
    assert (status(first["token"]), status(rotated["token"])) == (200, 200)  # overlap
    clock.now += timedelta(hours=3)
    assert (status(first["token"]), status(rotated["token"])) == (401, 200)
    clock.now += timedelta(days=11)
    assert status(rotated["token"]) == 401  # expired
    again = client.post(f"/v1/api-keys/{rotated['id']}/rotate", headers=admin)
    assert again.status_code == 409
    clock.now = datetime.now(UTC)
    second = new_key(client, admin, "fleet:read")
    instant = client.post(f"/v1/api-keys/{second['id']}/rotate", headers=admin,
                          json={"overlap_hours": 0}).json()  # fmt: skip
    assert (status(second["token"]), status(instant["token"])) == (401, 200)
    for _ in range(2):  # revoking twice changes nothing
        assert client.post(f"/v1/api-keys/{instant['id']}/revoke", headers=admin).status_code == 204
    assert status(instant["token"]) == 401
    listed = {k["id"]: k for k in client.get("/v1/api-keys", headers=admin).json()}
    assert listed[instant["id"]]["revoked_at"] is not None
    assert all("token" not in k and "token_hash" not in k for k in listed.values())


@pytest.mark.req("IN-01")
def test_last_use_is_written_at_most_once_an_hour(setup: Setup) -> None:
    owner, client, _, admin, clock = setup
    created = new_key(client, admin, "fleet:read")
    machine = bearer(created["token"])

    def last_used() -> datetime | None:
        keys = client.get("/v1/api-keys", headers=admin).json()
        value = next(k["last_used_at"] for k in keys if k["id"] == created["id"])
        return None if value is None else datetime.fromisoformat(value)

    assert last_used() is None
    client.get("/v1/vehicles", headers=machine)
    first = last_used()
    assert first is not None
    clock.now += timedelta(minutes=30)
    client.get("/v1/vehicles", headers=machine)
    assert last_used() == first
    clock.now += timedelta(hours=1)
    client.get("/v1/vehicles", headers=machine)
    later = last_used()
    assert later is not None
    assert later > first
    with Session(owner) as session:
        audited = session.execute(text("SELECT count(*) FROM audit_entries WHERE "
                                       "table_name = 'api_key_usage'")).scalar_one()  # fmt: skip
    assert audited == 0


@pytest.mark.req("SE-02")
def test_only_tenant_wide_administrators_manage_keys(setup: Setup) -> None:
    from tlo_api.auth.service import create_user
    from tlo_api.db.models import SiteRow

    owner, client, tenant, admin, _ = setup
    site = uuid.uuid4()
    with Session(owner) as session, session.begin():
        scope = text(
            "SELECT set_config('app.tenant_id', :t, true), set_config('app.actor', 'test', true)"
        )
        session.execute(scope, {"t": str(tenant)})
        session.add(SiteRow(id=site, tenant_id=tenant, name="Depot"))
        session.flush()
        create_user(session, tenant, "site-admin", PASSWORD, [Grant(Role.ADMIN, site)])
        create_user(session, tenant, "planner", PASSWORD, [Grant(Role.PLANNER)])
    for login in ("site-admin", "planner"):
        user = bearer(sign_in(client, tenant, login).json()["token"])
        body = {"name": "x", "scopes": ["plans:read"]}
        assert client.post("/v1/api-keys", headers=user, json=body).status_code == 403
        assert client.get("/v1/api-keys", headers=user).status_code == 403
    machine = bearer(new_key(client, admin, *[s.value for s in Scope])["token"])
    body = {"name": "escalate", "scopes": ["plans:read"]}
    assert client.post("/v1/api-keys", headers=machine, json=body).status_code == 403
    assert client.post("/v1/users", headers=machine, json={}).status_code == 403


@pytest.mark.req("SE-02")
@pytest.mark.req("IN-01")
def test_key_requests_are_validated_and_limited(setup: Setup) -> None:
    _, client, _, admin, clock = setup
    for body in ({"name": "x", "scopes": []}, {"name": "x", "scopes": ["plans:read"] * 2},
                 {"name": "x", "scopes": ["users:write"]},
                 {"name": "x", "scopes": ["plans:read"], "expires_in_days": 366},
                 {"name": "<script>", "scopes": ["plans:read"]},
                 {"name": "x", "scopes": ["plans:read"], "token": "mine"}):  # fmt: skip
        assert client.post("/v1/api-keys", headers=admin, json=body).status_code == 422, body
    unknown = uuid.uuid4()
    assert client.post(f"/v1/api-keys/{unknown}/revoke", headers=admin).status_code == 404
    assert client.post(f"/v1/api-keys/{unknown}/rotate", headers=admin).status_code == 404
    bad_overlap = client.post(f"/v1/api-keys/{unknown}/rotate", headers=admin,
                              json={"overlap_hours": 169})  # fmt: skip
    assert bad_overlap.status_code == 422
    clock.now += timedelta(days=2)  # one clock for every time of a key: no database conflict
    first = new_key(client, admin, "plans:read")
    for _ in range(MAX_ACTIVE - 1):
        new_key(client, admin, "plans:read")
    over = client.post("/v1/api-keys", headers=admin, json={"name": "x", "scopes": ["plans:read"]})
    assert over.status_code == 409
    # At the limit, a key can still be replaced with an overlap: it does not count against it.
    rotated = client.post(f"/v1/api-keys/{first['id']}/rotate", headers=admin)
    assert rotated.status_code == 201


@pytest.mark.req("SE-02")
@pytest.mark.req("PD-01")
def test_no_key_reaches_the_database_audit_or_logs(
    setup: Setup, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, client, tenant, admin, _ = setup
    monkeypatch.setattr(logging.getLogger("tlo_api"), "propagate", True)
    with caplog.at_level(logging.DEBUG, logger="tlo_api"):
        created = new_key(client, admin, "fleet:read")
        token = created["token"]
        client.get("/v1/vehicles", headers=bearer(token))
        client.get("/v1/plans", headers=bearer(token))  # refused: no scope
        refused = client.get("/v1/vehicles", headers=bearer(wrong_secret(token)))
        assert refused.status_code == 401
        rotated = client.post(f"/v1/api-keys/{created['id']}/rotate", headers=admin).json()
        client.post(f"/v1/api-keys/{rotated['id']}/revoke", headers=admin)
        client.get("/v1/vehicles", headers=admin)
    secrets_seen = (token, token[-43:], rotated["token"], rotated["token"][-43:])
    for secret in secrets_seen:
        assert secret not in caplog.text
    requests = [r for r in caplog.records if r.getMessage() == "request"]
    keyed = [r for r in requests if getattr(r, "actor", None) == f"key:{created['id']}"]
    # Every use of the key is in the request log (the capture may hold a record twice).
    used = {(r.__dict__["method"], r.__dict__["path"], r.__dict__["status"]) for r in keyed}
    assert used == {("GET", "/v1/vehicles", 200), ("GET", "/v1/plans", 403)}
    people = [r for r in requests if r.__dict__.get("path", "").startswith("/v1/api-keys")]
    assert people
    assert all(getattr(r, "actor", None) is None for r in people)
    with Session(owner) as session:
        stored = session.execute(text("SELECT token_hash FROM api_keys WHERE tenant_id = :t"),
                                 {"t": tenant}).scalars().all()  # fmt: skip
        audit = session.execute(text("SELECT coalesce(new_data, old_data)::text FROM "
                                     "audit_entries WHERE tenant_id = :t AND table_name = "
                                     "'api_keys'"), {"t": tenant}).scalars().all()  # fmt: skip
    assert len(stored) == 2
    assert all(len(h) == 64 for h in stored)
    assert token not in stored
    assert rotated["token"] not in stored
    assert audit
    for row in audit:
        assert "token_hash" not in row
        assert all(h not in row for h in stored)
        assert all(s not in row for s in secrets_seen)


@pytest.mark.req("SE-02")
def test_the_api_role_cannot_rewrite_or_delete_a_key(
    setup: Setup, engines: tuple[Engine, Engine]
) -> None:
    from sqlalchemy.exc import ProgrammingError
    from tlo_api.db.session import tenant_session

    _, client, tenant, admin, _ = setup
    _, api = engines
    created = new_key(client, admin, "plans:read")
    for statement in (
        "UPDATE api_keys SET scopes = ARRAY['plans:write']::varchar[] WHERE id = :k",
        "UPDATE api_keys SET token_hash = repeat('0', 64) WHERE id = :k",
        "DELETE FROM api_keys WHERE id = :k",
    ):
        with (pytest.raises(ProgrammingError, match="permission denied"),
              tenant_session(api, tenant, "user:test") as session):  # fmt: skip
            session.execute(text(statement), {"k": created["id"]})
    # Revocation and expiry only ever move one way, whoever updates the row.
    client.post(f"/v1/api-keys/{created['id']}/revoke", headers=admin)
    for statement, message in (
        ("UPDATE api_keys SET revoked_at = NULL WHERE id = :k", "stays revoked"),
        ("UPDATE api_keys SET expires_at = expires_at + interval '1 day' WHERE id = :k",
         "only move earlier"),
    ):  # fmt: skip
        with (pytest.raises(ProgrammingError, match=message),
              tenant_session(api, tenant, "user:test") as session):  # fmt: skip
            session.execute(text(statement), {"k": created["id"]})
