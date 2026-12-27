"""Tests for authentication and roles (plan step P1.27; SE-02, PD-01; ADR-0028).

Acceptance criteria: every endpoint requires an explicit role (a test enumerates the routes);
passwords are hashed with a modern algorithm; no secret in logs.
"""

from __future__ import annotations

import logging
import secrets
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session
from tlo_api.auth.admin import create_tenant, main
from tlo_api.auth.deps import PUBLIC_ROUTES, Requires
from tlo_api.auth.passwords import hash_password, verify_password
from tlo_api.auth.principal import Grant, Principal, PrincipalKind, Role
from tlo_api.main import create_app
from tlo_api.settings import Environment, Settings

TEST = Settings(env=Environment.TEST)
#: Fresh random passwords per run: nothing secret sits in the repository.
PASSWORD = secrets.token_urlsafe(18)
WRONG = PASSWORD + "-wrong"


#: Documentation routes served by FastAPI itself (outside production).
DOC_PATHS = frozenset({"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"})


def api_routes(routes: list[Any], inherited: list[Any] | None = None
               ) -> Iterator[tuple[APIRoute, list[Any]]]:  # fmt: skip
    """Every API route, also inside included routers, with the dependencies they inherit."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route, list(inherited or [])
        elif hasattr(route, "original_router"):  # FastAPI keeps included routers whole
            context = route.include_context
            extra = [d.dependency for d in context.dependencies]
            yield from api_routes(route.original_router.routes, [*(inherited or []), *extra])
        elif getattr(route, "path", None) not in DOC_PATHS:
            # Fail closed: a mounted app or another route type must be checked by hand.
            raise AssertionError(f"unknown route type {type(route).__name__}")


# --- without a database ------------------------------------------------------------------------


def unprotected(app: Any) -> tuple[list[str], set[tuple[str, str]]]:
    """Routes that are neither public nor guarded by a role, and every route seen."""
    missing, seen = [], set()
    for route, inherited in api_routes(app.routes):
        for method in route.methods:
            seen.add((method, route.path))
            if (method, route.path) in PUBLIC_ROUTES:
                continue
            calls = [d.call for d in route.dependant.dependencies] + inherited
            if not any(isinstance(c, Requires) for c in calls):
                missing.append(f"{method} {route.path}")
    return missing, seen


@pytest.mark.req("SE-02")
def test_every_route_requires_an_explicit_role_or_is_public() -> None:
    missing, seen = unprotected(create_app(TEST))
    assert missing == []
    assert seen >= PUBLIC_ROUTES
    assert len(seen) >= 6


def test_an_unguarded_route_is_found() -> None:
    app = create_app(TEST)

    @app.get("/v1/open")
    def open_route() -> None: ...

    assert unprotected(app)[0] == ["GET /v1/open"]
    app.mount("/static", create_app(TEST))
    with pytest.raises(AssertionError, match="unknown route type Mount"):
        unprotected(app)


@pytest.mark.req("PD-01")
def test_passwords_are_hashed_with_scrypt_and_a_random_salt() -> None:
    first, second = hash_password(PASSWORD), hash_password(PASSWORD)
    assert first.startswith("scrypt$14$8$5$")
    assert first != second  # fresh salt
    assert PASSWORD not in first
    assert verify_password(PASSWORD, first)
    assert not verify_password(PASSWORD + "x", first)
    assert not verify_password("x" * 2000, first)
    for broken in ("", "bcrypt$1$2$3$a$b", "scrypt$99$8$5$AAAA$AAAA", "scrypt$14$8$5$!!$!!",
                   "scrypt$a$8$5$AAAA$AAAA"):  # fmt: skip
        assert not verify_password(PASSWORD, broken)
    with pytest.raises(ValueError, match="12 to 1024"):
        hash_password("short")


def test_roles_count_per_site_or_for_every_site() -> None:
    site, other = uuid.uuid4(), uuid.uuid4()
    principal = Principal(uuid.uuid4(), uuid.uuid4(),
                          frozenset({Grant(Role.PLANNER, site), Grant(Role.QHSE)}),
                          PrincipalKind.USER)  # fmt: skip
    assert principal.has(frozenset({Role.PLANNER}))
    assert principal.has(frozenset({Role.PLANNER}), site)
    assert not principal.has(frozenset({Role.PLANNER}), other)
    assert principal.has(frozenset({Role.QHSE}), other)
    assert not principal.has(frozenset({Role.ADMIN}))
    assert principal.actor == f"user:{principal.subject_id}"
    with pytest.raises(ValueError, match="role"):
        Requires()


def test_without_a_database_authentication_answers_503_or_401() -> None:
    api = TestClient(create_app(TEST), raise_server_exceptions=False)
    body = {"tenant": str(uuid.uuid4()), "login": "admin", "password": PASSWORD}
    assert api.post("/v1/auth/login", json=body).json()["error"]["code"] == "service_unavailable"
    missing = api.get("/v1/auth/me")
    assert (missing.status_code, missing.headers["WWW-Authenticate"]) == (401, "Bearer")
    assert api.get("/v1/auth/me", headers={"Authorization": "Bearer x"}).status_code == 503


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


@pytest.fixture
def setup(engines: tuple[Engine, Engine]) -> tuple[Engine, TestClient, uuid.UUID]:
    owner, api = engines
    tenant = create_tenant(owner, "Acme", "admin", PASSWORD)
    settings = Settings(env=Environment.TEST, login_max_failures=3, max_concurrent_logins=64,
                        login_rate_per_min=1000)  # fmt: skip
    app = create_app(settings, engine=api)
    return owner, TestClient(app, raise_server_exceptions=False), tenant


def sign_in(client: TestClient, tenant: uuid.UUID, login: str = "admin",
            password: str = PASSWORD) -> Any:  # fmt: skip
    return client.post(
        "/v1/auth/login", json={"tenant": str(tenant), "login": login, "password": password}
    )


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.req("SE-02")
def test_an_account_signs_in_sees_its_roles_and_signs_out(
    setup: tuple[Engine, TestClient, uuid.UUID],
) -> None:
    _, client, tenant = setup
    response = sign_in(client, tenant)
    assert response.status_code == 200
    token = response.json()["token"]
    assert token.startswith(f"{tenant}.")
    me = client.get("/v1/auth/me", headers=bearer(token)).json()
    assert (me["tenant_id"], me["roles"]) == (
        str(tenant),
        [{"role": "admin", "site_id": None, "customer_id": None}],
    )
    assert client.post("/v1/auth/logout", headers=bearer(token)).status_code == 204
    gone = client.get("/v1/auth/me", headers=bearer(token))
    assert (gone.status_code, gone.json()["error"]["code"]) == (401, "unauthorized")


@pytest.mark.req("SE-02")
def test_every_refusal_looks_the_same(setup: tuple[Engine, TestClient, uuid.UUID]) -> None:
    _, client, tenant = setup
    answers = [sign_in(client, tenant, password=WRONG),
               sign_in(client, tenant, login="nobody"),
               sign_in(client, uuid.uuid4())]  # fmt: skip
    assert {(r.status_code, r.json()["error"]["message"]) for r in answers} == {
        (401, "invalid credentials")}  # fmt: skip
    for token in ("garbage", f"{uuid.uuid4()}.", f"{tenant}.forged-token"):
        assert client.get("/v1/auth/me", headers=bearer(token)).status_code == 401


def attempts(owner: Engine, tenant: uuid.UUID) -> tuple[int, bool]:
    """(failed logins in a row, locked) of the tenant's administrator."""
    with Session(owner) as session:
        query = text(
            "SELECT failed_logins, locked_until IS NOT NULL FROM login_attempts "
            "WHERE tenant_id = :t"
        )
        row = session.execute(query, {"t": tenant}).one()
    return int(row[0]), bool(row[1])


def expire_lock(owner: Engine, tenant: uuid.UUID) -> None:
    with Session(owner) as session, session.begin():
        session.execute(text("UPDATE login_attempts SET locked_until = now() - interval '1 s' "
                             "WHERE tenant_id = :t"), {"t": tenant})  # fmt: skip


@pytest.mark.req("SE-02")
def test_too_many_wrong_passwords_lock_the_account(setup: tuple[Engine, TestClient, uuid.UUID]
                                                   ) -> None:  # fmt: skip
    owner, client, tenant = setup
    for _ in range(3):
        assert sign_in(client, tenant, password=WRONG).status_code == 401
    assert attempts(owner, tenant) == (3, True)
    assert sign_in(client, tenant).status_code == 401  # locked, even with the right password
    expire_lock(owner, tenant)
    assert sign_in(client, tenant, password=WRONG).status_code == 401
    assert attempts(owner, tenant) == (1, False)  # a new count after the lock expired
    assert sign_in(client, tenant).status_code == 200
    assert attempts(owner, tenant) == (0, False)
    with Session(owner) as session, session.begin():
        session.execute(text("UPDATE users SET active = false WHERE tenant_id = :t"),
                        {"t": tenant})  # fmt: skip
    assert sign_in(client, tenant).status_code == 401
    assert attempts(owner, tenant) == (0, False)  # an inactive account counts nothing


@pytest.mark.req("SE-02")
def test_parallel_wrong_passwords_are_counted_one_by_one(
    setup: tuple[Engine, TestClient, uuid.UUID],
) -> None:
    owner, client, tenant = setup
    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(lambda _: sign_in(client, tenant, password=WRONG).status_code,
                              range(8)))  # fmt: skip
    assert codes == [401] * 8
    assert attempts(owner, tenant) == (3, True)  # never more guesses than the limit


@pytest.mark.req("SE-02")
def test_logins_are_throttled_per_tenant_and_in_parallel(engines: tuple[Engine, Engine]) -> None:
    from tlo_api.auth.service import AuthService, LoginBusyError

    owner, api = engines
    tenant = create_tenant(owner, "Acme", "admin", PASSWORD)
    app = create_app(Settings(env=Environment.TEST, login_rate_per_min=5), engine=api)
    client = TestClient(app, raise_server_exceptions=False)
    for _ in range(5):
        assert sign_in(client, tenant, password=WRONG).status_code == 401
    limited = sign_in(client, tenant)
    assert (limited.status_code, limited.headers["Retry-After"]) == (429, "60")
    service = AuthService(api, ttl_s=300, max_failures=5, lock_s=60, max_concurrent=1)
    assert service._slots.acquire(blocking=False)  # one login in progress
    with pytest.raises(LoginBusyError):
        service.login(tenant, "admin", PASSWORD)


@pytest.mark.req("SE-02")
def test_roles_decide_what_an_account_may_do(setup: tuple[Engine, TestClient, uuid.UUID]) -> None:
    owner, client, tenant = setup
    admin = bearer(sign_in(client, tenant).json()["token"])
    site = uuid.uuid4()
    with Session(owner) as session, session.begin():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant)})
        session.execute(text("INSERT INTO sites (id, tenant_id, name) VALUES (:s, :t, 'Depot')"),
                        {"s": site, "t": tenant})  # fmt: skip
    for login, role in (("planner-1", "planner"), ("driver-1", "driver"),
                        ("site-admin", "admin")):  # fmt: skip
        created = client.post(
            "/v1/users",
            headers=admin,
            json={
                "login": login,
                "password": PASSWORD,
                "roles": [{"role": role, "site_id": str(site)}],
            },
        )
        assert created.status_code == 201
    taken = client.post(
        "/v1/users",
        headers=admin,
        json={"login": "planner-1", "password": PASSWORD, "roles": [{"role": "planner"}]},
    )
    assert (taken.status_code, taken.json()["error"]["details"][0]["path"]) == (409, "login")
    planner = bearer(sign_in(client, tenant, "planner-1").json()["token"])
    driver = bearer(sign_in(client, tenant, "driver-1").json()["token"])
    load_list = {
        "name": "l",
        "lines": [
            {
                "id": "a",
                "article": {
                    "reference": "B",
                    "designation": "Box",
                    "gross_mass_kg": 20,
                    "shape": {
                        "kind": "box",
                        "size": {"length_cm": 60, "width_cm": 40, "height_cm": 40},
                    },
                },
            }
        ],
    }
    assert client.post("/v1/load-lists/check", headers=planner, json=load_list).status_code == 200
    refused = client.post("/v1/load-lists/check", headers=driver, json=load_list)
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "forbidden")
    users = client.post(
        "/v1/users",
        headers=planner,
        json={"login": "x-1", "password": PASSWORD, "roles": [{"role": "admin"}]},
    )
    assert users.status_code == 403
    weak = client.post(
        "/v1/users",
        headers=admin,
        json={"login": "weak-1", "password": "short", "roles": [{"role": "loader"}]},
    )
    assert weak.status_code == 422
    unknown = client.post("/v1/users", headers=admin, json={
        "login": "elsewhere", "password": PASSWORD,
        "roles": [{"role": "loader", "site_id": str(uuid.uuid4())}]})  # fmt: skip
    assert (unknown.status_code, unknown.json()["error"]["details"][0]["path"]) == (422, "roles")
    # An administrator of one site cannot create accounts (it could grant wider rights).
    site_admin = bearer(sign_in(client, tenant, "site-admin").json()["token"])
    escalate = client.post("/v1/users", headers=site_admin, json={
        "login": "boss", "password": PASSWORD, "roles": [{"role": "admin"}]})  # fmt: skip
    assert escalate.status_code == 403


@pytest.mark.req("PD-01", "SE-02")
def test_no_secret_reaches_the_database_audit_or_logs(
    setup: tuple[Engine, TestClient, uuid.UUID],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, client, tenant = setup
    monkeypatch.setattr(logging.getLogger("tlo_api"), "propagate", True)
    with caplog.at_level(logging.DEBUG, logger="tlo_api"):
        sign_in(client, tenant, password=WRONG)
        token = sign_in(client, tenant).json()["token"]
        client.get("/v1/auth/me", headers=bearer(token))
    for secret in (PASSWORD, WRONG, token, token.partition(".")[2]):
        assert secret not in caplog.text
    assert "admin" not in caplog.text  # the login name is not logged either, only the account id
    with Session(owner) as session:
        stored = session.execute(text("SELECT password_hash FROM users WHERE tenant_id = :t"),
                                 {"t": tenant}).scalar_one()  # fmt: skip
        tokens = session.execute(text("SELECT token_hash FROM sessions WHERE tenant_id = :t"),
                                 {"t": tenant}).scalars().all()  # fmt: skip
        audit = session.execute(text("SELECT coalesce(old_data, new_data)::text FROM "
                                     "audit_entries WHERE tenant_id = :t AND table_name = "
                                     "'users'"), {"t": tenant}).scalars().all()  # fmt: skip
    assert stored.startswith("scrypt$")
    assert token not in tokens
    assert all(len(t) == 64 for t in tokens)
    assert audit
    assert all("password_hash" not in row and "scrypt$" not in row for row in audit)
    assert all('"login"' not in row for row in audit)  # erasable, so not in the audit trail


def test_the_bootstrap_command_creates_a_tenant(
    engines: tuple[Engine, Engine],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from db_support import owner_url

    monkeypatch.delenv("ADMIN_DATABASE_URL", raising=False)
    with pytest.raises(SystemExit):
        main(["create-tenant", "Acme", "--admin-login", "admin"])
    monkeypatch.setenv("ADMIN_DATABASE_URL", owner_url())
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    assert main(["create-tenant", "Acme", "--admin-login", "admin"]) == 0
    printed = capsys.readouterr().out.strip()
    assert uuid.UUID(printed)
    assert PASSWORD not in printed
