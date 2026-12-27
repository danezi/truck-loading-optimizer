"""Single sign-on against a real Keycloak (plan step P2.23; IN-10, SE-02; ADR-0054).

Acceptance criterion: "Login with an external identity provider (Keycloak container) in an
integration test". The test sets up a realm, a public client with PKCE, a group mapper and
two people through Keycloak's admin API. A person in the mapped group signs in through the
real login form and gets the mapped role; a person in no mapped group gets none.

``TEST_KEYCLOAK_URL`` (e.g. ``http://localhost:18080``) and ``TEST_KEYCLOAK_ADMIN_PASSWORD``
name a disposable Keycloak (``start-dev``); CI starts one with a random password. Without
them the test is skipped, unless ``REQUIRE_KEYCLOAK=1`` (CI), which makes that an error.
The passwords of the people are random too: nothing secret sits in the repository.
"""

from __future__ import annotations

import html
import json
import os
import re
import secrets
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from sqlalchemy import Engine
from tlo_api.auth.oidc import pkce_challenge

REDIRECT = "http://localhost:5173/auth/callback"
CLIENT = "tlo-web"
#: Keycloak's group mapper: the group names (not paths) in the ID token's ``groups`` claim.
MAPPER = {"claim.name": "groups", "full.path": "false", "id.token.claim": "true",
          "access.token.claim": "false", "userinfo.token.claim": "false"}  # fmt: skip
#: Fresh random passwords per run.
PASSWORD = secrets.token_urlsafe(18)


def keycloak() -> tuple[str, str]:
    """Keycloak's URL and admin password, or skip (or fail in CI) when none is configured."""
    url, password = os.environ.get("TEST_KEYCLOAK_URL"), os.environ.get(
        "TEST_KEYCLOAK_ADMIN_PASSWORD")  # fmt: skip
    if not url or not password:
        if os.environ.get("REQUIRE_KEYCLOAK") == "1":
            raise RuntimeError("REQUIRE_KEYCLOAK=1 but TEST_KEYCLOAK_URL or "
                               "TEST_KEYCLOAK_ADMIN_PASSWORD is not set")  # fmt: skip
        pytest.skip("no Keycloak (set TEST_KEYCLOAK_URL)", allow_module_level=True)
    return url.rstrip("/"), password


BASE, ADMIN_PASSWORD = keycloak()


def call(method: str, url: str, token: str | None = None, body: Any = None,
         form: dict[str, str] | None = None) -> Any:  # fmt: skip
    """One request to Keycloak's admin or token API; the JSON answer, if any."""
    data, headers = None, {}
    if form is not None:
        data = urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)  # noqa: S310
    with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310  test container
        raw = answer.read()
    return json.loads(raw) if raw else None


def admin_token() -> str:
    answer = call("POST", f"{BASE}/realms/master/protocol/openid-connect/token", form={
        "grant_type": "password", "client_id": "admin-cli", "username": "admin",
        "password": ADMIN_PASSWORD})  # fmt: skip
    return str(answer["access_token"])


@pytest.fixture(scope="module")
def realm() -> Iterator[str]:
    """A fresh realm with the client, the group mapper, alice (planner group) and bob."""
    name = f"tlo-{secrets.token_hex(4)}"
    token = admin_token()
    admin = f"{BASE}/admin/realms"
    call("POST", admin, token, {"realm": name, "enabled": True})
    call("POST", f"{admin}/{name}/clients", token, {
        "clientId": CLIENT, "publicClient": True, "standardFlowEnabled": True,
        "directAccessGrantsEnabled": False, "implicitFlowEnabled": False,
        "redirectUris": [REDIRECT], "webOrigins": [],
        "attributes": {"pkce.code.challenge.method": "S256"},
        "protocolMappers": [{
            "name": "groups", "protocol": "openid-connect",
            "protocolMapper": "oidc-group-membership-mapper",
            "config": MAPPER}]})  # fmt: skip
    call("POST", f"{admin}/{name}/groups", token, {"name": "tlo-planners"})
    credential = {"type": "password", "value": PASSWORD, "temporary": False}
    for login, groups in (("alice", ["/tlo-planners"]), ("bob", [])):
        call("POST", f"{admin}/{name}/users", token, {
            "username": login, "enabled": True, "email": f"{login}@example.test",
            "emailVerified": True, "firstName": login.title(), "lastName": "Test",
            "groups": groups, "requiredActions": [],
            "credentials": [credential]})  # fmt: skip
    yield name
    call("DELETE", f"{admin}/{name}", admin_token())


class _Cookies(urllib.request.BaseHandler):
    """Keep every cookie of the one test host and send it back (a browser's minimum).

    ``http.cookiejar`` rejects cookies of the host name ``localhost`` (no dot in it), which
    Keycloak in a container is reached by; this test talks to that one host only.
    """

    def __init__(self) -> None:
        self.jar: dict[str, str] = {}

    def http_request(self, request: urllib.request.Request) -> urllib.request.Request:
        if self.jar:
            request.add_unredirected_header(
                "Cookie", "; ".join(f"{k}={v}" for k, v in self.jar.items()))  # fmt: skip
        return request

    def http_response(self, request: urllib.request.Request, response: Any) -> Any:
        for header in response.headers.get_all("Set-Cookie") or []:
            name, _, rest = header.partition("=")
            self.jar[name.strip()] = rest.split(";", 1)[0]
        return response

    https_request = http_request
    https_response = http_response


class _StopAtCallback(urllib.request.HTTPRedirectHandler):
    """Follow Keycloak's own redirects, but stop where it sends the browser back to TLO."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any,
                         newurl: str) -> Any:  # fmt: skip
        if newurl.startswith(REDIRECT):
            return None  # urllib then raises HTTPError with the Location header
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def sign_in_at_keycloak(authorization_url: str, login: str) -> dict[str, str]:
    """Do what a person does in the browser; the query Keycloak sends back to TLO."""
    browser = urllib.request.build_opener(_Cookies(), _StopAtCallback())
    with browser.open(authorization_url, timeout=30) as page:
        form = page.read().decode()
    match = re.search(r'<form[^>]*id="kc-form-login"[^>]*action="([^"]+)"', form)
    assert match, "Keycloak's login form was not found"
    action = html.unescape(match.group(1))
    body = urlencode({"username": login, "password": PASSWORD, "credentialId": ""}).encode()
    with pytest.raises(urllib.error.HTTPError) as stopped:
        browser.open(action, data=body, timeout=30)
    location = stopped.value.headers["Location"]
    assert location.startswith(REDIRECT), location
    return {k: v[0] for k, v in parse_qs(urlsplit(location).query).items()}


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


@pytest.mark.req("IN-10")
@pytest.mark.req("SE-02")
def test_sign_in_with_keycloak_maps_groups_to_roles(
    engines: tuple[Engine, Engine], realm: str
) -> None:
    from test_plans import Tenant

    # Keycloak runs on the loopback address over HTTP: allowed here on purpose, as for a
    # self-hosted provider in development (never in production for HTTP).
    tenant = Tenant(engines, oidc_redirect_uri=REDIRECT, oidc_allow_http=True,
                    oidc_private_hosts="localhost")  # fmt: skip
    issuer = f"{BASE}/realms/{realm}"
    saved = tenant.client.put("/v1/auth/oidc/config", headers=tenant.admin, json={
        "issuer": issuer, "client_id": CLIENT, "client_secret": None, "role_claim": "groups",
        "rules": [{"value": "tlo-planners", "role": "planner"}]})  # fmt: skip
    assert saved.status_code == 200, saved.text

    def login(person: str) -> Any:
        verifier = secrets.token_urlsafe(48)
        started = tenant.client.post("/v1/auth/oidc/start", json={
            "tenant": str(tenant.id), "code_challenge": pkce_challenge(verifier)})  # fmt: skip
        assert started.status_code == 200, started.text
        back = sign_in_at_keycloak(started.json()["authorization_url"], person)
        assert back["state"] == started.json()["state"]
        assert back.get("iss", issuer) == issuer  # Keycloak names itself (RFC 9207)
        return tenant.client.post("/v1/auth/oidc/callback", json={
            "state": back["state"], "code": back["code"], "code_verifier": verifier,
            "iss": back.get("iss")})  # fmt: skip

    alice = login("alice")
    assert alice.status_code == 200, alice.text
    bearer = {"Authorization": f"Bearer {alice.json()['token']}"}
    me = tenant.client.get("/v1/auth/me", headers=bearer).json()
    assert [(r["role"], r["site_id"]) for r in me["roles"]] == [("planner", None)]
    bob = login("bob")
    assert bob.status_code == 403
    assert bob.json()["error"]["code"] == "no_role"
