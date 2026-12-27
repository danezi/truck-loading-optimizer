"""SAML sign-in against a real Keycloak (plan step P2.24; IN-10, SE-02; ADR-0055).

Acceptance criterion: login with a SAML identity provider in an integration test. The test
sets up a realm, a SAML client for the tenant (signed assertions, persistent NameID, a group
attribute) and two people through Keycloak's admin API. TLO reads Keycloak's metadata from its
URL. A person in the mapped group signs in through the real login form and Keycloak's
auto-submitted answer form; a person in no mapped group gets no role.

Same environment as ``test_oidc_keycloak.py`` (``TEST_KEYCLOAK_URL``,
``TEST_KEYCLOAK_ADMIN_PASSWORD``, ``REQUIRE_KEYCLOAK``).
"""

from __future__ import annotations

import html
import re
import secrets
import urllib.request
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from sqlalchemy import Engine
from test_oidc_keycloak import BASE, PASSWORD, _Cookies, admin_token, call
from tlo_api.auth.oidc import pkce_challenge

REDIRECT = "http://localhost:5173/auth/callback"
#: The API's public address as Keycloak sees it; the browser posts there (here: the test).
API = "http://localhost:8000"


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


def realm_for(entity_id: str, acs: str) -> str:
    """A fresh realm with TLO's SAML client, a group mapper, alice (planners) and bob."""
    name = f"tlo-saml-{secrets.token_hex(4)}"
    token = admin_token()
    admin = f"{BASE}/admin/realms"
    call("POST", admin, token, {"realm": name, "enabled": True})
    # The set-up of docs/integration/sso.md: assertions signed, requests not required to be signed.
    call(
        "POST",
        f"{admin}/{name}/clients",
        token,
        {
            "clientId": entity_id,
            "protocol": "saml",
            "enabled": True,
            "redirectUris": [acs],
            "frontchannelLogout": False,
            "attributes": {
                "saml.assertion.signature": "true",
                "saml.server.signature": "false",
                "saml.client.signature": "false",
                "saml.encrypt": "false",
                "saml_name_id_format": "persistent",
                "saml_force_name_id_format": "true",
                "saml.signature.algorithm": "RSA_SHA256",
                "saml_signature_canonicalization_method": "http://www.w3.org/2001/10/xml-exc-c14n#",
                "saml_assertion_consumer_url_post": acs,
            },
            "protocolMappers": [
                {
                    "name": "groups",
                    "protocol": "saml",
                    "protocolMapper": "saml-group-membership-mapper",
                    "config": {
                        "attribute.name": "tlo-roles",
                        "full.path": "false",
                        "single": "false",
                        "attribute.nameformat": "Basic",
                    },
                }
            ],
        },
    )
    call("POST", f"{admin}/{name}/groups", token, {"name": "tlo-planners"})
    credential = {"type": "password", "value": PASSWORD, "temporary": False}
    for login, groups in (("alice", ["/tlo-planners"]), ("bob", [])):
        call(
            "POST",
            f"{admin}/{name}/users",
            token,
            {
                "username": login,
                "enabled": True,
                "email": f"{login}@example.test",
                "emailVerified": True,
                "firstName": login.title(),
                "lastName": "Test",
                "groups": groups,
                "requiredActions": [],
                "credentials": [credential],
            },
        )
    return name


def sign_in_at_keycloak(sign_in_url: str, login: str) -> tuple[str, dict[str, str]]:
    """Do what a person does in the browser; where Keycloak's answer form posts, and its fields."""
    browser = urllib.request.build_opener(_Cookies())
    with browser.open(sign_in_url, timeout=30) as page:
        form = page.read().decode()
    match = re.search(r'<form[^>]*id="kc-form-login"[^>]*action="([^"]+)"', form)
    assert match, "Keycloak's login form was not found"
    action = html.unescape(match.group(1))
    body = urlencode({"username": login, "password": PASSWORD, "credentialId": ""}).encode()
    with browser.open(action, data=body, timeout=30) as page:
        answer = page.read().decode()
    # The HTTP-POST binding: a page whose form the browser submits to TLO by itself.
    target = re.search(r'<form[^>]*action="([^"]+)"', answer)
    assert target, answer[:500]
    fields = dict(re.findall(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', answer))
    return html.unescape(target.group(1)), {k: html.unescape(v) for k, v in fields.items()}


@pytest.mark.req("IN-10")
@pytest.mark.req("SE-02")
def test_sign_in_with_keycloak_saml_maps_groups_to_roles(engines: tuple[Engine, Engine]) -> None:
    from test_plans import Tenant

    # Keycloak runs on the loopback address over HTTP: allowed here on purpose, as for a
    # self-hosted provider in development (never in production for HTTP).
    tenant = Tenant(
        engines,
        oidc_redirect_uri=REDIRECT,
        saml_base_url=API,
        oidc_allow_http=True,
        oidc_private_hosts="localhost",
    )
    entity_id = f"{API}/v1/auth/saml/metadata/{tenant.id}"
    acs = f"{API}/v1/auth/saml/acs/{tenant.id}"
    realm = realm_for(entity_id, acs)
    try:
        saved = tenant.client.put(
            "/v1/auth/saml/config",
            headers=tenant.admin,
            json={
                "metadata_url": f"{BASE}/realms/{realm}/protocol/saml/descriptor",
                "role_attribute": "tlo-roles",
                "rules": [{"value": "tlo-planners", "role": "planner"}],
            },
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["idp_entity_id"] == f"{BASE}/realms/{realm}"

        def login(person: str) -> Any:
            verifier = secrets.token_urlsafe(48)
            started = tenant.client.post(
                "/v1/auth/sso/start",
                json={"tenant": str(tenant.id), "code_challenge": pkce_challenge(verifier)},
            )
            assert started.status_code == 200, started.text
            assert started.json()["kind"] == "saml"
            action, fields = sign_in_at_keycloak(started.json()["authorization_url"], person)
            assert action == acs
            posted = tenant.client.post(urlsplit(action).path, data=fields, follow_redirects=False)
            assert posted.status_code == 303, posted.text
            back = {
                k: v[0] for k, v in parse_qs(urlsplit(posted.headers["location"]).query).items()
            }
            assert back.get("state") == started.json()["state"], back
            assert "code" in back, back
            return tenant.client.post(
                "/v1/auth/sso/callback",
                json={"state": back["state"], "code": back["code"], "code_verifier": verifier},
            )

        alice = login("alice")
        assert alice.status_code == 200, alice.text
        bearer = {"Authorization": f"Bearer {alice.json()['token']}"}
        me = tenant.client.get("/v1/auth/me", headers=bearer).json()
        assert [(r["role"], r["site_id"]) for r in me["roles"]] == [("planner", None)]
        bob = login("bob")
        assert bob.status_code == 403
        assert bob.json()["error"]["code"] == "no_role"
    finally:
        call("DELETE", f"{BASE}/admin/realms/{realm}", admin_token())
