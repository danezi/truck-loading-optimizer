"""SAML sign-in against the database and through the API (plan step P2.24; IN-10, SE-02).

Acceptance criteria: login with a SAML identity provider (the Keycloak test is in
``test_saml_keycloak.py``; here answers signed at run time cover every branch); an unmapped
person gets no role; the request, the one-time code and PKCE are checked; an answer works
once; one provider kind per tenant.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import uuid
import zlib
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from saml_support import Answer, Signer, b64, metadata_xml, rsa_signer
from sqlalchemy import Engine, text
from tlo_api.auth.oidc import OidcClient, pkce_challenge
from tlo_api.auth.safe_xml import parse
from tlo_api.outbound import Answer as HttpAnswer

REDIRECT = "https://tlo.example.test/auth/callback"
BASE = "https://api.tlo.example.test"
METADATA_URL = "https://idp.example.test/realms/acme/protocol/saml/descriptor"
IDP = "https://idp.example.test/realms/acme"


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


class MetadataHost:
    """Serves the provider's metadata to the API's outbound client (no network)."""

    def __init__(self, signers: tuple[Signer, ...] = ()) -> None:
        self.body, self.status, self.calls = metadata_xml(signers), 200, 0

    def fetch(self, method: str, url: str, headers: Any, body: Any, owner: str) -> HttpAnswer:
        self.calls += 1
        return HttpAnswer(self.status, "application/samlmetadata+xml", self.body)


class Saml:
    """A tenant with SAML sign-in, and a browser's part of the flow."""

    def __init__(self, engines: tuple[Engine, Engine], **settings: Any) -> None:
        from test_plans import Tenant

        self.owner, self.api = engines
        self.host = MetadataHost()
        client = OidcClient(timeout_s=2, fetch=self.host.fetch)
        options = {"oidc_redirect_uri": REDIRECT, "saml_base_url": BASE, **settings}
        self.tenant = Tenant(engines, ports={"oidc_client": client}, **options)
        self.client, self.admin = self.tenant.client, self.tenant.admin
        self.site = uuid.uuid4()
        with self.owner.begin() as connection:
            connection.execute(
                text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(self.tenant.id)}
            )
            connection.execute(
                text("INSERT INTO sites (id, tenant_id, name) VALUES (:s, :t, 'Depot')"),
                {"s": self.site, "t": self.tenant.id},
            )

    @property
    def sp(self) -> str:
        return f"{BASE}/v1/auth/saml/metadata/{self.tenant.id}"

    @property
    def acs(self) -> str:
        return f"{BASE}/v1/auth/saml/acs/{self.tenant.id}"

    def configure(self, **changes: Any) -> Any:
        body = {
            "metadata_xml": metadata_xml().decode(),
            "role_attribute": "tlo-roles",
            "rules": [
                {"value": "planner", "role": "planner"},
                {"value": "loader", "role": "loader", "site_id": str(self.site)},
            ],
            **changes,
        }
        return self.client.put(
            "/v1/auth/saml/config",
            headers=self.admin,
            json={k: v for k, v in body.items() if v is not None},
        )

    def start(self, verifier: str | None = None) -> tuple[dict[str, Any], str, str]:
        """The start answer, the verifier, and the AuthnRequest ID the provider receives."""
        verifier = verifier or secrets.token_urlsafe(32)
        started = self.client.post(
            "/v1/auth/sso/start",
            json={"tenant": str(self.tenant.id), "code_challenge": pkce_challenge(verifier)},
        )
        assert started.status_code == 200, started.text
        query = parse_qs(urlsplit(started.json()["authorization_url"]).query)
        request = parse(zlib.decompress(base64.b64decode(query["SAMLRequest"][0]), -15))
        assert query["RelayState"][0] == started.json()["state"].split(".")[1]
        return started.json(), verifier, request.get("ID", "")

    def answer(self, request_id: str, **changes: Any) -> Answer:
        now = datetime.now(UTC)
        values = {
            "in_response_to": request_id,
            "audience": self.sp,
            "recipient": self.acs,
            "destination": self.acs,
            "issue_instant": now,
            "not_before": now - timedelta(seconds=5),
            "not_on_or_after": now + timedelta(minutes=5),
            "confirmation_until": now + timedelta(minutes=5),
            "assertion_id": "_" + secrets.token_hex(16),
            **changes,
        }
        return Answer(**values)

    def post(self, xml: bytes, relay: str, tenant: uuid.UUID | None = None) -> dict[str, str]:
        """Post the answer as the provider's form does; the query of the redirect."""
        posted = self.client.post(
            f"/v1/auth/saml/acs/{tenant or self.tenant.id}",
            data={"SAMLResponse": b64(xml), "RelayState": relay},
            follow_redirects=False,
        )
        assert posted.status_code == 303, posted.text
        assert posted.headers["cache-control"] == "no-store"
        location = posted.headers["location"]
        assert location.startswith(REDIRECT + "?")
        return {k: v[0] for k, v in parse_qs(urlsplit(location).query).items()}

    def login(self, **changes: Any) -> Any:
        started, verifier, request_id = self.start()
        relay = started["state"].split(".")[1]
        back = self.post(self.answer(request_id, **changes).xml(), relay)
        assert back["state"] == started["state"], back
        assert "code" in back, back
        return self.client.post(
            "/v1/auth/sso/callback",
            json={"state": back["state"], "code": back["code"], "code_verifier": verifier},
        )

    def me(self, answer: Any) -> Any:
        assert answer.status_code == 200, answer.text
        token = answer.json()["token"]
        return self.client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()

    def rows(self, sql: str) -> list[Any]:
        with self.owner.begin() as connection:
            return list(connection.execute(text(sql), {"t": self.tenant.id}))


@pytest.mark.req("IN-10")
@pytest.mark.req("SE-02")
def test_a_person_signs_in_with_saml_and_gets_mapped_roles(engines: tuple[Engine, Engine]) -> None:
    saml = Saml(engines)
    saved = saml.configure()
    assert saved.status_code == 200, saved.text
    view = saved.json()
    assert view["idp_entity_id"] == IDP
    assert view["sp_entity_id"] == saml.sp
    assert view["acs_url"] == saml.acs
    assert (
        view["certificates"][0]["sha256"]
        == __import__("hashlib").sha256(rsa_signer().der).hexdigest()
    )
    first = saml.me(saml.login(attributes={"tlo-roles": ["planner", "loader", "other"]}))
    assert {(r["role"], r["site_id"]) for r in first["roles"]} == {
        ("planner", None),
        ("loader", str(saml.site)),
    }
    # The directory decides: a second login with fewer roles removes the others.
    second = saml.me(saml.login(attributes={"tlo-roles": ["loader"]}))
    assert second["user_id"] == first["user_id"]
    assert [r["role"] for r in second["roles"]] == ["loader"]
    # The provider's audit entries name SSO, never the NameID.
    users = saml.rows(
        "SELECT login, sso_key FROM users WHERE tenant_id = :t AND sso_key IS NOT NULL"
    )
    assert len(users) == 1
    assert "person-0001" not in users[0].login
    trail = saml.rows("SELECT new_data::text AS d FROM audit_entries WHERE tenant_id = :t")
    assert all("person-0001" not in (row.d or "") for row in trail)


@pytest.mark.req("IN-10")
def test_a_person_without_a_mapped_role_gets_no_account(engines: tuple[Engine, Engine]) -> None:
    saml = Saml(engines)
    assert saml.configure().status_code == 200
    refused = saml.login(attributes={"tlo-roles": ["visitor"]})
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "no_role"
    assert saml.rows("SELECT id FROM users WHERE tenant_id = :t AND sso_key IS NOT NULL") == []


@pytest.mark.req("IN-10")
@pytest.mark.req("SE-02")
def test_the_code_works_once_with_its_verifier_only(engines: tuple[Engine, Engine]) -> None:
    saml = Saml(engines)
    assert saml.configure().status_code == 200
    started, verifier, request_id = saml.start()
    back = saml.post(saml.answer(request_id).xml(), started["state"].split(".")[1])
    stolen = saml.client.post(
        "/v1/auth/sso/callback",
        json={
            "state": back["state"],
            "code": back["code"],
            "code_verifier": secrets.token_urlsafe(32),
        },
    )
    assert stolen.status_code == 401
    # The failed try used the request up: the right verifier is too late now.
    late = saml.client.post(
        "/v1/auth/sso/callback",
        json={"state": back["state"], "code": back["code"], "code_verifier": verifier},
    )
    assert late.status_code == 401

    started, verifier, request_id = saml.start()
    back = saml.post(saml.answer(request_id).xml(), started["state"].split(".")[1])
    wrong = saml.client.post(
        "/v1/auth/sso/callback",
        json={"state": back["state"], "code": secrets.token_urlsafe(32), "code_verifier": verifier},
    )
    assert wrong.status_code == 401

    started, verifier, _ = saml.start()  # no answer yet: there is no code to redeem
    early = saml.client.post(
        "/v1/auth/sso/callback",
        json={"state": started["state"], "code": "x", "code_verifier": verifier},
    )
    assert early.status_code == 401


@pytest.mark.req("IN-10")
def test_an_expired_code_is_refused(engines: tuple[Engine, Engine]) -> None:
    saml = Saml(engines)
    assert saml.configure().status_code == 200
    started, verifier, request_id = saml.start()
    back = saml.post(saml.answer(request_id).xml(), started["state"].split(".")[1])
    with saml.owner.begin() as connection:
        connection.execute(
            text(
                "UPDATE saml_login_requests SET code_expires_at = now() "
                "- interval '1 second' WHERE tenant_id = :t"
            ),
            {"t": saml.tenant.id},
        )
    late = saml.client.post(
        "/v1/auth/sso/callback",
        json={"state": back["state"], "code": back["code"], "code_verifier": verifier},
    )
    assert late.status_code == 401


@pytest.mark.req("IN-10")
@pytest.mark.req("SE-02")
def test_an_answer_works_once_and_for_its_own_request(engines: tuple[Engine, Engine]) -> None:
    saml = Saml(engines)
    assert saml.configure().status_code == 200
    started, _, request_id = saml.start()
    relay = started["state"].split(".")[1]
    xml = saml.answer(request_id).xml()
    assert "code" in saml.post(xml, relay)
    assert saml.post(xml, relay) == {"error": "invalid", "state": started["state"]}
    # The same answer for another login of the same tenant: it names the first request.
    other, _, _ = saml.start()
    other_relay = other["state"].split(".")[1]
    assert saml.post(xml, other_relay)["error"] == "invalid"
    # Even with the request open again (a race), the assertion ID is known: refused.
    started, _, request_id = saml.start()
    relay = started["state"].split(".")[1]
    xml = saml.answer(request_id, assertion_id="_replayed").xml()
    assert "code" in saml.post(xml, relay)
    with saml.owner.begin() as connection:
        connection.execute(
            text("UPDATE saml_login_requests SET code_hash = NULL WHERE tenant_id = :t"),
            {"t": saml.tenant.id},
        )
    assert saml.post(xml, relay)["error"] == "invalid"


@pytest.mark.req("IN-10")
def test_the_answer_post_is_checked(engines: tuple[Engine, Engine]) -> None:
    saml = Saml(engines)
    assert saml.configure().status_code == 200
    started, _, request_id = saml.start()
    relay = started["state"].split(".")[1]
    # Another tenant's address: the request is not found there.
    other = Saml(engines)
    assert other.configure().status_code == 200
    assert saml.post(saml.answer(request_id).xml(), relay, other.tenant.id)["error"] == "invalid"
    denied = saml.answer(request_id, status="urn:oasis:names:tc:SAML:2.0:status:Responder")
    started, _, request_id = saml.start()
    relay = started["state"].split(".")[1]
    assert saml.post(denied.xml(), relay)["error"] == "denied"
    started, _, request_id = saml.start()
    relay = started["state"].split(".")[1]
    attacker = saml.answer(request_id).xml(signer=rsa_signer(seed=2))
    assert saml.post(attacker, relay)["error"] == "invalid"
    # A refused answer ends the login: even the right answer cannot complete it afterwards.
    state_hash = hashlib.sha256(started["state"].encode()).hexdigest()
    with saml.owner.begin() as connection:
        left = connection.execute(
            text("SELECT id FROM saml_login_requests WHERE state_hash = :h"), {"h": state_hash}
        ).all()
    assert left == []
    assert saml.post(saml.answer(request_id).xml(), relay)["error"] == "invalid"
    assert saml.post(b"<x/>", "short") == {"error": "invalid"}
    url = f"/v1/auth/saml/acs/{saml.tenant.id}"
    as_json = saml.client.post(url, json={"SAMLResponse": "x"}, follow_redirects=False)
    assert as_json.status_code == 415
    huge = saml.client.post(
        url, data={"SAMLResponse": "A" * 600_000, "RelayState": relay}, follow_redirects=False
    )
    assert huge.status_code == 413
    garbage = saml.client.post(
        url, data={"SAMLResponse": "%%%", "RelayState": relay}, follow_redirects=False
    )
    assert parse_qs(urlsplit(garbage.headers["location"]).query)["error"] == ["invalid"]


@pytest.mark.req("IN-10")
def test_metadata_of_tlo_is_public_and_needs_the_base_url(engines: tuple[Engine, Engine]) -> None:
    saml = Saml(engines)
    answer = saml.client.get(f"/v1/auth/saml/metadata/{saml.tenant.id}")
    assert answer.status_code == 200
    assert answer.headers["content-type"].startswith("application/samlmetadata+xml")
    root = parse(answer.content)
    assert root.get("entityID") == saml.sp
    off = Saml(engines, saml_base_url=None)
    assert off.client.get(f"/v1/auth/saml/metadata/{off.tenant.id}").status_code == 503
    assert off.configure().status_code == 503


@pytest.mark.req("IN-10")
def test_one_provider_kind_per_tenant(engines: tuple[Engine, Engine]) -> None:
    saml = Saml(engines)
    assert saml.configure().status_code == 200
    with saml.owner.begin() as connection:
        connection.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(saml.tenant.id)}
        )
        with pytest.raises(Exception, match="tlo_sso_one_kind"):
            connection.execute(
                text(
                    "INSERT INTO oidc_providers (id, tenant_id, issuer, client_id, scopes,"
                    " role_claim, role_rules) VALUES (gen_random_uuid(), :t, 'https://x', 'c',"
                    " '{}', 'g', '[]')"
                ),
                {"t": saml.tenant.id},
            )
    oidc = saml.client.put(
        "/v1/auth/oidc/config",
        headers=saml.admin,
        json={"issuer": IDP, "client_id": "c", "rules": [{"value": "v", "role": "planner"}]},
    )
    assert oidc.status_code in (409, 422)  # 422 when the issuer is checked first
    assert saml.client.delete("/v1/auth/saml/config", headers=saml.admin).status_code == 204
    assert saml.client.get("/v1/auth/saml/config", headers=saml.admin).status_code == 404
    started = saml.client.post(
        "/v1/auth/sso/start", json={"tenant": str(saml.tenant.id), "code_challenge": "a" * 43}
    )
    assert started.status_code == 404


@pytest.mark.req("IN-10")
def test_a_saml_provider_is_refused_next_to_an_oidc_one(engines: tuple[Engine, Engine]) -> None:
    saml = Saml(engines)
    with saml.owner.begin() as connection:
        connection.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(saml.tenant.id)}
        )
        connection.execute(
            text(
                "INSERT INTO oidc_providers (id, tenant_id, issuer, client_id, scopes, role_claim,"
                " role_rules) VALUES (gen_random_uuid(), :t, 'https://x', 'c', '{}', 'g', '[]')"
            ),
            {"t": saml.tenant.id},
        )
    refused = saml.configure()
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "conflict"


@pytest.mark.req("IN-10")
def test_config_is_checked_and_belongs_to_tenant_admins(engines: tuple[Engine, Engine]) -> None:
    saml = Saml(engines)
    planner = saml.tenant.user("planner1", "planner")
    assert saml.client.get("/v1/auth/saml/config", headers=planner).status_code == 403
    signed = saml.configure(metadata_xml=metadata_xml(binding="HTTP-POST").decode())
    assert signed.status_code == 422
    assert signed.json()["error"]["details"][0]["path"] == "metadata_xml"
    neither = saml.configure(metadata_xml=None)
    assert neither.status_code == 422  # nothing stored yet to keep
    both = saml.configure(metadata_url=METADATA_URL)
    assert both.status_code == 422
    unknown_site = saml.configure(
        rules=[{"value": "x", "role": "loader", "site_id": str(uuid.uuid4())}]
    )
    assert unknown_site.status_code == 422
    assert saml.configure().status_code == 200
    # Only the rules change: the stored metadata is kept.
    kept = saml.configure(metadata_xml=None, role_attribute="groups")
    assert kept.status_code == 200
    assert kept.json()["idp_entity_id"] == IDP
    private = saml.configure(metadata_xml=None, metadata_url="https://10.0.0.1/metadata")
    assert private.status_code == 422
    assert private.json()["error"]["details"][0]["path"] == "metadata_url"


@pytest.mark.req("IN-10")
def test_metadata_from_a_url_is_read_again_after_a_day(engines: tuple[Engine, Engine]) -> None:
    saml = Saml(engines)
    saved = saml.configure(metadata_xml=None, metadata_url=METADATA_URL)
    assert saved.status_code == 200, saved.text
    assert saved.json()["metadata_refreshed_at"] is not None
    assert saml.host.calls == 1
    saml.start()
    assert saml.host.calls == 1  # fresh: not read again
    # A day later the provider rotated its key: the next start reads the metadata again.
    new = rsa_signer(seed=1)
    saml.host.body = metadata_xml((new,))
    with saml.owner.begin() as connection:
        connection.execute(
            text(
                "UPDATE saml_providers SET metadata_refreshed_at = now() - "
                "interval '25 hours' WHERE tenant_id = :t"
            ),
            {"t": saml.tenant.id},
        )
    started, verifier, request_id = saml.start()
    assert saml.host.calls == 2
    back = saml.post(saml.answer(request_id).xml(signer=new), started["state"].split(".")[1])
    assert "code" in back
    # A failed refresh keeps the stored values and tells administrators; one try per 10 min.
    saml.host.status = 500
    with saml.owner.begin() as connection:
        connection.execute(
            text(
                "UPDATE saml_providers SET metadata_refreshed_at = now() - "
                "interval '25 hours' WHERE tenant_id = :t"
            ),
            {"t": saml.tenant.id},
        )
    app = saml.client.app
    app.state.saml._refreshing.clear()  # type: ignore[attr-defined]
    saml.start()
    saml.start()
    assert saml.host.calls == 3
    view = saml.client.get("/v1/auth/saml/config", headers=saml.admin).json()
    assert "HTTP 500" in view["refresh_error"]
    assert view["certificates"][0]["sha256"] == __import__("hashlib").sha256(new.der).hexdigest()
    del verifier


@pytest.mark.req("IN-10")
def test_the_old_oidc_steps_say_they_are_deprecated(engines: tuple[Engine, Engine]) -> None:
    saml = Saml(engines)
    answer = saml.client.post(
        "/v1/auth/oidc/start", json={"tenant": str(saml.tenant.id), "code_challenge": "a" * 43}
    )
    assert answer.headers["deprecation"] == "@1798329600"
    assert answer.headers["sunset"] == "Mon, 27 Dec 2027 00:00:00 GMT"
    assert 'rel="successor-version"' in answer.headers["link"]
