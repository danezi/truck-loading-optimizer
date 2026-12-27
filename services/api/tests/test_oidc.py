"""Tests for single sign-on with OpenID Connect (plan step P2.23; IN-10, SE-02; ADR-0054).

Acceptance criteria: login with an external identity provider (the Keycloak test is in
``test_oidc_keycloak.py``; here an in-process fake provider covers every branch); an unmapped
user gets no role; state, nonce and PKCE are verified.
"""

from __future__ import annotations

import base64
import json
import secrets
import time
import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from hypothesis import given
from hypothesis import strategies as st
from pydantic import SecretStr
from sqlalchemy import Engine, text
from tlo_api.auth.oidc import (
    Discovery,
    IdTokenError,
    KeySet,
    OidcClient,
    ProviderError,
    RoleRule,
    TokenRefusedError,
    UnknownKeyError,
    authorization_url,
    claim_values,
    digest,
    map_roles,
    pkce_challenge,
    sso_key,
    verify_id_token,
)
from tlo_api.auth.principal import Grant, Role
from tlo_api.auth.secret_box import SecretBox, SecretBoxError
from tlo_api.outbound import Answer, LookupBusyError
from tlo_api.settings import Settings, SettingsError, load_settings
from tlo_api.webhooks.targets import TargetError

ISSUER = "https://idp.example.com/realms/acme"
CLIENT = "tlo-web"
REDIRECT = "https://tlo.example.com/auth/callback"
NONCE = "n-0S6_WzA2Mj"
SERVER_KEY = "k" * 40  # test-only key material, generated for nothing else
#: Fresh client secrets per run, with characters that need form-encoding (RFC 6749 §2.3.1).
SECRET = secrets.token_urlsafe(12) + ":&"
OTHER_SECRET = secrets.token_urlsafe(12)


def rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


KEY = rsa_key()
OTHER = rsa_key()


def jwk(private: Any, kid: str, **extra: Any) -> dict[str, Any]:
    algorithm = jwt.algorithms.RSAAlgorithm if isinstance(private, rsa.RSAPrivateKey) else (
        jwt.algorithms.ECAlgorithm)  # fmt: skip
    data: dict[str, Any] = json.loads(algorithm.to_jwk(private.public_key()))
    return {**data, "kid": kid, "use": "sig", **extra}


def key_set(*keys: dict[str, Any]) -> KeySet:
    return KeySet.from_dict({"keys": list(keys)})


KEYS = key_set(jwk(KEY, "k1"))


def claims(**changes: Any) -> dict[str, Any]:
    now = int(time.time())
    base = {"iss": ISSUER, "aud": CLIENT, "sub": "alice-sub", "iat": now, "exp": now + 300,
            "nonce": NONCE, "groups": ["tlo-planners"]}  # fmt: skip
    base.update(changes)
    return {k: v for k, v in base.items() if v is not None}


def sign(body: Mapping[str, Any], private: Any = KEY, kid: str | None = "k1",
         alg: str = "RS256") -> str:  # fmt: skip
    headers = {"kid": kid} if kid is not None else {}
    return jwt.encode(dict(body), private, algorithm=alg, headers=headers)


def tamper(token: str) -> str:
    """The token with the first character of its signature changed."""
    head, body, signature = token.split(".")
    return f"{head}.{body}.{'B' if signature[0] == 'A' else 'A'}{signature[1:]}"


def forge(header: Mapping[str, Any], body: Mapping[str, Any]) -> str:
    """A token with any header and a meaningless signature (for checks before the signature)."""

    def part(data: Mapping[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()

    return f"{part(header)}.{part(body)}.c2lnbmF0dXJl"


def check(token: str, keys: KeySet = KEYS, nonce: str = NONCE) -> dict[str, Any]:
    return verify_id_token(token, keys, issuer=ISSUER, client_id=CLIENT, nonce_hash=digest(nonce))


# --- ID token checks ---------------------------------------------------------------------------


@pytest.mark.req("IN-10")
def test_a_valid_id_token_passes() -> None:
    assert check(sign(claims()))["sub"] == "alice-sub"


@pytest.mark.req("IN-10")
@pytest.mark.parametrize(
    ("token", "reason"),
    [
        pytest.param(lambda: sign(claims(), OTHER), "InvalidSignatureError", id="other-key"),
        pytest.param(lambda: sign(claims(iss="https://evil.example.com")), "InvalidIssuerError",
                     id="issuer"),
        pytest.param(lambda: sign(claims(aud="someone-else")), "InvalidAudienceError", id="aud"),
        pytest.param(lambda: sign(claims(aud=[CLIENT, "api"])), "azp_mismatch",
                     id="several-aud-no-azp"),
        pytest.param(lambda: sign(claims(azp="someone-else")), "azp_mismatch", id="azp"),
        pytest.param(lambda: sign(claims(exp=int(time.time()) - 120)), "ExpiredSignatureError",
                     id="expired"),
        pytest.param(lambda: sign(claims(iat=int(time.time()) + 600)), "ImmatureSignatureError",
                     id="future"),
        pytest.param(lambda: sign(claims(iat=int(time.time()) - 900)), "too_old", id="old"),
        pytest.param(lambda: sign(claims(nonce="another")), "nonce_mismatch", id="nonce"),
        pytest.param(lambda: sign(claims(nonce=None)), "MissingRequiredClaimError",
                     id="no-nonce"),
        pytest.param(lambda: sign(claims(sub="x" * 256)), "subject_invalid", id="long-sub"),
        pytest.param(lambda: sign(claims(sub="a\nb")), "subject_invalid", id="sub-newline"),
        pytest.param(lambda: tamper(sign(claims(), alg="PS256")), "InvalidSignatureError",
                     id="tampered"),
        pytest.param(lambda: "not.a.token", "malformed", id="malformed"),
    ],
)  # fmt: skip
def test_id_token_checks_refuse(token: Any, reason: str) -> None:
    with pytest.raises(IdTokenError) as raised:
        check(token())
    assert raised.value.code == reason


@pytest.mark.req("IN-10")
def test_azp_and_several_audiences_pass_when_azp_is_the_client() -> None:
    assert check(sign(claims(aud=[CLIENT, "api"], azp=CLIENT)))["azp"] == CLIENT


@pytest.mark.req("IN-10")
def test_symmetric_and_unsigned_tokens_are_refused() -> None:
    hmac_token = jwt.encode(claims(), "shared-secret-of-at-least-32-bytes!", algorithm="HS256")
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').rstrip(b"=").decode()
    body = base64.urlsafe_b64encode(json.dumps(claims()).encode()).rstrip(b"=").decode()
    for token in (hmac_token, f"{header}.{body}."):
        with pytest.raises(IdTokenError) as raised:
            check(token)
        assert raised.value.code == "algorithm_refused"


@pytest.mark.req("IN-10")
def test_the_key_must_fit_the_algorithm() -> None:
    ec_key = ec.generate_private_key(ec.SECP256R1())
    keys = key_set(jwk(KEY, "k1"), jwk(ec_key, "e1"))
    assert check(sign(claims(), ec_key, "e1", "ES256"), keys)["sub"] == "alice-sub"
    # An EC header naming the RSA key, or an RSA key that declares another algorithm.
    with pytest.raises(IdTokenError, match="key_mismatch"):
        check(sign(claims(), ec_key, "k1", "ES256"), keys)
    with pytest.raises(IdTokenError, match="key_mismatch"):
        check(sign(claims()), key_set(jwk(KEY, "k1", alg="PS256")))
    with pytest.raises(IdTokenError, match="key_mismatch"):  # P-256 key, P-384 algorithm
        check(forge({"alg": "ES384", "kid": "e1"}, claims()), keys)


@pytest.mark.req("IN-10")
def test_keys_are_chosen_by_kid_and_never_guessed() -> None:
    with pytest.raises(UnknownKeyError):
        check(sign(claims(), kid="k9"))
    assert check(sign(claims(), kid=None))["sub"] == "alice-sub"  # one key: it is the one
    two = key_set(jwk(KEY, "k1"), jwk(OTHER, "k2"))
    with pytest.raises(IdTokenError, match="no_key_id"):
        check(sign(claims(), kid=None), two)
    encryption_only = key_set(jwk(KEY, "k1", use="enc"))
    with pytest.raises(UnknownKeyError):
        check(sign(claims()), encryption_only)


# --- PKCE, URLs, claims ------------------------------------------------------------------------


@pytest.mark.req("SE-02")
@given(st.text(alphabet="ABCabc019-._~", min_size=43, max_size=128))
def test_pkce_challenges_are_s256_base64url(verifier: str) -> None:
    challenge = pkce_challenge(verifier)
    assert len(challenge) == 43
    assert "=" not in challenge
    padded = base64.urlsafe_b64decode(challenge + "=")
    assert padded == __import__("hashlib").sha256(verifier.encode()).digest()


@pytest.mark.req("IN-10")
def test_the_authorization_url_asks_for_the_code_flow_with_pkce() -> None:
    base = "https://idp.example.com"
    discovery = Discovery(ISSUER, f"{base}/auth?tenant=1", f"{base}/token", f"{base}/keys")
    url = authorization_url(discovery, client_id=CLIENT, redirect_uri=REDIRECT,
                            scopes=["groups", "openid"], state="s", nonce="n",
                            challenge="c")  # fmt: skip
    parts = urlsplit(url)
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert query == {"tenant": "1", "response_type": "code", "client_id": CLIENT,
                     "redirect_uri": REDIRECT, "scope": "openid groups", "state": "s",
                     "nonce": "n", "code_challenge": "c",
                     "code_challenge_method": "S256"}  # fmt: skip


@pytest.mark.req("IN-10")
def test_claim_values_and_role_rules() -> None:
    token = {"groups": ["a", "b", 3], "realm_access": {"roles": ["x"]}, "one": "solo",
             "https://example.com/roles": ["ns"], "weird": {"a": 1}}  # fmt: skip
    assert claim_values(token, "groups") == ["a", "b"]
    assert claim_values(token, "realm_access.roles") == ["x"]
    assert claim_values(token, "one") == ["solo"]
    assert claim_values(token, "https://example.com/roles") == ["ns"]
    assert claim_values(token, "weird") == []
    assert claim_values(token, "missing.path") == []
    site = uuid.uuid4()
    rules = [RoleRule("a", Role.PLANNER), RoleRule("x", Role.LOADER, site),
             RoleRule("zzz", Role.ADMIN)]  # fmt: skip
    assert map_roles(["a", "x"], rules) == {Grant(Role.PLANNER), Grant(Role.LOADER, site)}
    assert map_roles(["nothing"], rules) == frozenset()


@pytest.mark.req("PD-01")
def test_the_sso_key_is_pseudonymous_and_separates_issuers() -> None:
    key = sso_key(ISSUER, "alice-sub")
    assert len(key) == 64
    assert "alice" not in key
    assert key != sso_key("https://other.example.com", "alice-sub")


# --- client secrets ----------------------------------------------------------------------------


@pytest.mark.req("SE-02")
def test_client_secrets_are_sealed_per_tenant_and_key() -> None:
    box, tenant, other = SecretBox(SERVER_KEY), uuid.uuid4(), uuid.uuid4()
    sealed = box.seal(tenant, "client-secret-value")
    assert b"client-secret-value" not in sealed
    assert box.open(tenant, sealed) == "client-secret-value"
    assert box.seal(tenant, "same") != box.seal(tenant, "same")  # a fresh nonce each time
    for broken in (lambda: box.open(other, sealed),
                   lambda: SecretBox("z" * 40).open(tenant, sealed),
                   lambda: box.open(tenant, sealed[:-1] + bytes([sealed[-1] ^ 1])),
                   lambda: box.open(tenant, b"\x02" + sealed[1:]),
                   lambda: box.open(tenant, b"\x01")):  # fmt: skip
        with pytest.raises(SecretBoxError):
            broken()
    with pytest.raises(ValueError, match="32"):
        SecretBox("short")


# --- settings ----------------------------------------------------------------------------------


@pytest.mark.req("SE-02")
@pytest.mark.parametrize(
    "environ",
    [
        {"TLO_OIDC_SECRET_KEY": "short"},
        {"TLO_ENV": "production", "TLO_OIDC_ALLOW_HTTP": "true"},
        {"TLO_OIDC_REDIRECT_URI": "http://tlo.example.com/auth/callback"},
        {"TLO_OIDC_REDIRECT_URI": "https://tlo.example.com/auth/callback#x"},
        {"TLO_OIDC_REDIRECT_URI": "javascript:alert(1)"},
        {"TLO_OIDC_TIMEOUT_S": "13"},  # longer than the 12 s budget of a whole callback
        {"TLO_OIDC_TIMEOUT_S": "5", "TLO_REQUEST_TIMEOUT_S": "8"},  # half of 8 s is 4 s
        {"TLO_OIDC_PRIVATE_HOSTS": "idp/realms"},
    ],
)
def test_invalid_oidc_settings_stop_the_start(environ: dict[str, str]) -> None:
    with pytest.raises(SettingsError):
        load_settings(environ)


@pytest.mark.req("SE-02")
def test_oidc_settings_defaults() -> None:
    settings = load_settings({"TLO_OIDC_REDIRECT_URI": REDIRECT, "TLO_ENV": "production",
                              "TLO_OIDC_PRIVATE_HOSTS": " Keycloak.corp ,idp.lan,"})  # fmt: skip
    assert (settings.oidc_redirect_uri, settings.oidc_timeout) == (REDIRECT, 5.0)
    assert settings.oidc_budget == 12.0
    assert settings.oidc_hosts == {"keycloak.corp", "idp.lan"}
    assert Settings().oidc_hosts == frozenset()
    assert Settings(request_timeout_s=6).oidc_timeout == 3.0
    dev_uri = "http://localhost:5173/auth/callback"
    local = load_settings({"TLO_OIDC_ALLOW_HTTP": "true", "TLO_OIDC_REDIRECT_URI": dev_uri})
    assert local.oidc_allow_http


# --- the provider client -----------------------------------------------------------------------


@dataclass
class FakeProvider:
    """An identity provider in memory: discovery, keys, authorization and token endpoint.

    It behaves like a real one where TLO depends on it: a code works once, for the redirect
    address and the PKCE challenge it was issued for, and the ID token carries the nonce of
    the authorization request.
    """

    issuer: str = ISSUER
    private: Any = field(default_factory=lambda: KEY)
    kid: str = "k1"
    discovery_changes: dict[str, Any] = field(default_factory=dict)
    token_changes: dict[str, Any] = field(default_factory=dict)
    codes: dict[str, dict[str, Any]] = field(default_factory=dict)
    calls: list[tuple[str, str]] = field(default_factory=list)
    requests: list[tuple[Mapping[str, str], bytes]] = field(default_factory=list)
    client_secret: str | None = None

    def document(self) -> dict[str, Any]:
        base = self.issuer
        return {"issuer": base, "authorization_endpoint": f"{base}/auth",
                "token_endpoint": f"{base}/token", "jwks_uri": f"{base}/certs",
                "code_challenge_methods_supported": ["plain", "S256"],
                **self.discovery_changes}  # fmt: skip

    def fetch(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None,
              owner: str) -> Answer:  # fmt: skip
        self.calls.append((method, url))
        if url == f"{self.issuer}/.well-known/openid-configuration":
            return Answer(200, "application/json", json.dumps(self.document()).encode())
        if url == f"{self.issuer}/certs":
            keys = {"keys": [jwk(self.private, self.kid)]}
            return Answer(200, "application/json", json.dumps(keys).encode())
        if url == f"{self.issuer}/token" and method == "POST":
            self.requests.append((headers, body or b""))
            return self.token(
                headers, {k: v[0] for k, v in parse_qs((body or b"").decode()).items()}
            )
        return Answer(404, "text/plain", b"")

    def authorize(self, url: str, subject: str = "alice-sub", groups: list[str] | None = None,
                  **token: Any) -> tuple[str, str]:  # fmt: skip
        """Sign a person in: the code and the state the browser comes back with."""
        query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert query["code_challenge_method"] == "S256"
        assert query["response_type"] == "code"
        code = secrets.token_urlsafe(16)
        self.codes[code] = {
            "challenge": query["code_challenge"], "nonce": query["nonce"],
            "redirect_uri": query["redirect_uri"], "client_id": query["client_id"],
            "sub": subject, "groups": ["tlo-planners"] if groups is None else groups,
            "token": token}  # fmt: skip
        return code, query["state"]

    def token(self, headers: Mapping[str, str], form: dict[str, str]) -> Answer:
        grant = self.codes.pop(form.get("code", ""), None)
        if self.client_secret is not None:  # form-encoded parts, as RFC 6749 §2.3.1 says
            pair = f"{quote(CLIENT, safe='')}:{quote(self.client_secret, safe='')}"
            expected = base64.b64encode(pair.encode()).decode()
            if headers.get("Authorization") != f"Basic {expected}":
                return Answer(401, "application/json", b'{"error": "invalid_client"}')
        challenge = pkce_challenge(form.get("code_verifier", ""))
        if (grant is None or form.get("redirect_uri") != grant["redirect_uri"]
                or challenge != grant["challenge"]):  # fmt: skip
            return Answer(400, "application/json", b'{"error": "invalid_grant"}')
        body = claims(sub=grant["sub"], nonce=grant["nonce"], groups=grant["groups"],
                      aud=grant["client_id"], iss=self.issuer)  # fmt: skip
        body.update(grant["token"])
        body.update(self.token_changes)
        token = sign({k: v for k, v in body.items() if v is not None}, self.private, self.kid)
        return Answer(200, "application/json", json.dumps({"id_token": token}).encode())


def client_for(provider: FakeProvider, **options: Any) -> OidcClient:
    return OidcClient(timeout_s=2, fetch=provider.fetch, **options)


@pytest.mark.req("IN-10")
def test_discovery_is_checked_and_cached() -> None:
    provider = FakeProvider()
    client = client_for(provider)
    found = client.discover(ISSUER)
    assert found.token_endpoint == f"{ISSUER}/token"
    client.discover(ISSUER)
    assert provider.calls.count(("GET", f"{ISSUER}/.well-known/openid-configuration")) == 1


@pytest.mark.req("IN-10")
@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"issuer": "https://evil.example.com"}, "issuer_mismatch"),
        ({"token_endpoint": None}, "endpoint_missing"),
        ({"jwks_uri": "http://idp.example.com/certs"}, "address_refused"),
        ({"token_endpoint": "https://10.0.0.5/token"}, "address_refused"),
        ({"code_challenge_methods_supported": ["plain"]}, "no_pkce"),
    ],
)
def test_unusable_discovery_documents_are_refused(changes: dict[str, Any], code: str) -> None:
    with pytest.raises(ProviderError) as raised:
        client_for(FakeProvider(discovery_changes=changes)).discover(ISSUER)
    assert raised.value.code == code


@pytest.mark.req("IN-10")
def test_provider_answers_must_be_small_json_objects() -> None:
    def answer(body: bytes, status: int = 200) -> OidcClient:
        return OidcClient(timeout_s=2, fetch=lambda *_: Answer(status, "application/json", body))

    for body, code in ((b"[]", "not_json"), (b"{", "not_json"), (b" " * 1_048_577, "too_large")):
        with pytest.raises(ProviderError) as raised:
            answer(body).discover(ISSUER)
        assert raised.value.code == code
    with pytest.raises(ProviderError, match="HTTP 500") as raised:
        answer(b"{}", 500).discover(ISSUER)
    assert raised.value.transient
    with pytest.raises(ProviderError) as raised:
        answer(b"{}", 404).discover(ISSUER)
    assert not raised.value.transient


@pytest.mark.req("IN-10")
def test_addresses_are_checked_like_webhook_targets() -> None:
    strict = OidcClient(timeout_s=1, resolver=lambda _h, _p: ["10.0.0.1"])
    for url in ("http://idp.example.com", "https://localhost/realms/x", "https://10.1.2.3/x"):
        with pytest.raises(ProviderError, match=r"reachable|https"):
            strict.check_address(url)
    with pytest.raises(ProviderError) as raised:  # a public name resolving to a private address
        strict.discover("https://idp.example.com")
    assert raised.value.code == "address_refused"
    relaxed = OidcClient(timeout_s=1, allow_http=True, private_hosts=["LocalHost"])
    relaxed.check_address("http://localhost:8080/realms/x")
    with pytest.raises(ProviderError):  # only the listed host
        relaxed.check_address("http://keycloak:8080/realms/x")


@pytest.mark.req("IN-10")
def test_refusals_do_not_tell_which_internal_names_exist() -> None:
    """T32: "does not resolve" and "not public" give one message to the administrator."""

    def unresolvable(_h: str, _p: int) -> list[str]:
        raise TargetError("the name does not resolve")

    messages = set()
    for resolver in (unresolvable, lambda _h, _p: ["10.0.0.1"], lambda _h, _p: []):
        with pytest.raises(ProviderError) as raised:
            OidcClient(timeout_s=1, resolver=resolver).discover("https://idp.example.com")
        messages.add(str(raised.value))
    assert len(messages) == 1


@pytest.mark.req("IN-10")
def test_metadata_addresses_stay_refused_for_allowed_private_hosts() -> None:
    def client(address: str) -> OidcClient:
        return OidcClient(timeout_s=1, private_hosts=["idp.corp"],
                          resolver=lambda _h, _p: [address])  # fmt: skip

    for address in ("169.254.169.254", "::ffff:169.254.169.254", "fd00:ec2::254", "fe80::1",
                    "100.100.100.200", "0.0.0.0", "224.0.0.1"):  # noqa: S104  # fmt: skip
        with pytest.raises(ProviderError) as raised:
            client(address).discover("https://idp.corp")
        assert raised.value.code == "address_refused", address
    for url in ("https://169.254.169.254/x", "https://[fd00:ec2::254]/x"):
        with pytest.raises(ProviderError):
            OidcClient(timeout_s=1, private_hosts=["169.254.169.254", "fd00:ec2::254"]
                       ).check_address(url)  # fmt: skip
    # A private address of a listed host is fine: the request then fails on the network.
    with pytest.raises(ProviderError) as raised:
        OidcClient(timeout_s=0.5, private_hosts=["idp.corp"],
                   resolver=lambda _h, _p: ["127.0.0.1"]
                   ).discover("https://idp.corp:1029")  # fmt: skip
    assert raised.value.code in {"unreachable", "timeout"}
    assert raised.value.transient


@pytest.mark.req("IN-10")
def test_lookups_are_shared_per_tenant_and_reused_for_a_minute() -> None:
    """Two people of one company can sign in at once; a lookup is reused for 60 s (M4)."""
    import threading

    release, entered, now = threading.Event(), threading.Semaphore(0), [0.0]
    seen: list[str] = []

    def slow(host: str, _p: int) -> list[str]:
        seen.append(host)
        entered.release()
        release.wait(5)
        return ["10.0.0.1"]

    client = OidcClient(timeout_s=5, private_hosts=["idp.corp", "other.corp"], resolver=slow,
                        clock=lambda: now[0])  # fmt: skip
    results: list[str] = []

    def run(host: str) -> None:
        try:
            client._resolve(host, 443, 5, "oidc:tenant")
            results.append("ok")
        except LookupBusyError:
            results.append("busy")

    threads = [threading.Thread(target=run, args=(h,)) for h in ("idp.corp", "other.corp")]
    for thread in threads:
        thread.start()
    assert entered.acquire(timeout=5)  # both run at once
    assert entered.acquire(timeout=5)
    with pytest.raises(LookupBusyError):  # a third for the same tenant waits for neither
        client._resolve("third.corp", 443, 5, "oidc:tenant")
    release.set()
    for thread in threads:
        thread.join(5)
    assert results == ["ok", "ok"]
    client._resolve("idp.corp", 443, 5, "oidc:tenant")
    assert seen.count("idp.corp") == 1  # reused
    now[0] += 61
    client._resolve("idp.corp", 443, 5, "oidc:tenant")
    assert seen.count("idp.corp") == 2


@pytest.mark.req("IN-10")
def test_a_sign_in_step_has_one_deadline_for_all_its_requests() -> None:
    calls: list[str] = []

    def fetch(method: str, url: str, *_: Any) -> Answer:
        calls.append(url)
        raise AssertionError("never reached")  # pragma: no cover

    client = OidcClient(timeout_s=5, fetch=fetch)
    assert client._wait() == 5
    with client.deadline(0.5):
        assert 0 < client._wait() <= 0.5
    with client.deadline(0), pytest.raises(ProviderError) as raised:
        client._wait()
    assert (raised.value.code, raised.value.transient) == ("timeout", True)


@pytest.mark.req("IN-10")
def test_keys_are_cached_and_refreshed_at_most_once_a_minute() -> None:
    provider, now = FakeProvider(), [1000.0]
    client = client_for(provider, clock=lambda: now[0])
    discovery = client.discover(ISSUER)
    client.keys(discovery)
    client.keys(discovery)
    client.keys(discovery, refresh=True)
    client.keys(discovery, refresh=True)  # within the minute: the cached set
    assert provider.calls.count(("GET", f"{ISSUER}/certs")) == 2
    now[0] += 61
    client.keys(discovery, refresh=True)
    assert provider.calls.count(("GET", f"{ISSUER}/certs")) == 3
    broken = OidcClient(timeout_s=1, fetch=lambda *_: Answer(200, "", b'{"keys": [{"kty": "X"}]}'))
    with pytest.raises(ProviderError, match="no usable key"):
        broken.keys(discovery)


@pytest.mark.req("IN-10")
def test_redeeming_a_code_with_and_without_a_secret() -> None:
    provider = FakeProvider(client_secret=SECRET)
    client = client_for(provider)
    discovery = client.discover(ISSUER)
    verifier = secrets.token_urlsafe(32)
    url = authorization_url(discovery, client_id=CLIENT, redirect_uri=REDIRECT, scopes=[],
                            state="s", nonce=NONCE, challenge=pkce_challenge(verifier))  # fmt: skip
    code, _ = provider.authorize(url)
    with pytest.raises(TokenRefusedError) as raised:  # the secret is required by this client
        client.redeem(discovery, client_id=CLIENT, client_secret=None, code=code,
                      verifier=verifier, redirect_uri=REDIRECT)  # fmt: skip
    assert raised.value.code == "invalid_client"
    code, _ = provider.authorize(url)
    token = client.redeem(discovery, client_id=CLIENT, client_secret=SECRET, code=code,
                          verifier=verifier, redirect_uri=REDIRECT)  # fmt: skip
    assert check(token)["sub"] == "alice-sub"
    headers, body = provider.requests[-1]
    # RFC 6749 §2.3.1: both parts form-encoded before Basic; the secret is not in the body.
    pair = base64.b64decode(headers["Authorization"].split()[1]).decode()
    assert pair == f"tlo-web:{SECRET[:-2]}%3A%26"
    assert SECRET[:-2].encode() not in body
    with pytest.raises(TokenRefusedError, match="invalid_grant"):  # a code works once
        client.redeem(discovery, client_id=CLIENT, client_secret=SECRET, code=code,
                      verifier=verifier, redirect_uri=REDIRECT)  # fmt: skip
    public = FakeProvider()
    code, _ = public.authorize(url)
    client_for(public).redeem(discovery, client_id=CLIENT, client_secret=None, code=code,
                              verifier=verifier, redirect_uri=REDIRECT)  # fmt: skip
    assert parse_qs(public.requests[-1][1].decode())["client_id"] == [CLIENT]
    assert "Authorization" not in public.requests[-1][0]


@pytest.mark.req("IN-10")
def test_token_endpoint_errors_are_logged_by_code_only() -> None:
    def answer(body: bytes, status: int) -> str:
        client = OidcClient(timeout_s=1, fetch=lambda *_: Answer(status, "", body))
        discovery = Discovery(ISSUER, "a", "https://idp.example.com/t", "k")
        with pytest.raises((TokenRefusedError, ProviderError)) as raised:
            client.redeem(discovery, client_id=CLIENT, client_secret=None, code="c",
                          verifier="v" * 43, redirect_uri=REDIRECT)  # fmt: skip
        return raised.value.code

    assert answer(b'{"error": "invalid_grant"}', 400) == "invalid_grant"
    assert answer(b'{"error": "Code <script>"}', 400) == "token_refused"
    assert answer(b"not json", 400) == "token_refused"
    assert answer(b'{"access_token": "a"}', 200) == "no_id_token"


# --- the login flow against the database ------------------------------------------------------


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


class Sso:
    """A tenant with single sign-on through a fake provider, and a browser's part of the flow."""

    def __init__(self, engines: tuple[Engine, Engine], provider: FakeProvider | None = None,
                 **settings: Any) -> None:  # fmt: skip
        from test_plans import Tenant

        self.owner, self.api = engines
        self.provider = provider or FakeProvider()
        options = {"oidc_redirect_uri": REDIRECT, "oidc_secret_key": SecretStr(SERVER_KEY),
                   **settings}  # fmt: skip
        self.tenant = Tenant(engines, ports={"oidc_client": client_for(self.provider)}, **options)
        self.client, self.admin = self.tenant.client, self.tenant.admin
        with self.owner.begin() as connection:
            self.site = uuid.uuid4()
            connection.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                               {"t": str(self.tenant.id)})  # fmt: skip
            connection.execute(text("INSERT INTO sites (id, tenant_id, name) VALUES "
                                    "(:s, :t, 'Depot')"),
                               {"s": self.site, "t": self.tenant.id})  # fmt: skip

    def configure(self, **changes: Any) -> Any:
        body = {"issuer": ISSUER, "client_id": CLIENT, "role_claim": "groups",
                "rules": [{"value": "tlo-planners", "role": "planner"},
                          {"value": "tlo-loaders", "role": "loader", "site_id": str(self.site)}],
                **changes}  # fmt: skip
        return self.client.put("/v1/auth/oidc/config", headers=self.admin, json=body)

    def start(self, verifier: str | None = None) -> tuple[Any, str]:
        verifier = verifier or secrets.token_urlsafe(32)
        answer = self.client.post("/v1/auth/oidc/start", json={
            "tenant": str(self.tenant.id), "code_challenge": pkce_challenge(verifier)})  # fmt: skip
        return answer, verifier

    def login(self, subject: str = "alice-sub", groups: list[str] | None = None,
              **callback: Any) -> Any:  # fmt: skip
        started, verifier = self.start()
        assert started.status_code == 200, started.text
        code, state = self.provider.authorize(started.json()["authorization_url"], subject, groups)
        assert state == started.json()["state"]
        body = {"state": state, "code": code, "code_verifier": verifier, **callback}
        return self.client.post("/v1/auth/oidc/callback", json=body)

    def me(self, answer: Any) -> Any:
        assert answer.status_code == 200, answer.text
        token = answer.json()["token"]
        return self.client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()

    def rows(self, sql: str) -> list[Any]:
        with self.owner.begin() as connection:
            return list(connection.execute(text(sql), {"t": self.tenant.id}))


@pytest.mark.req("IN-10")
@pytest.mark.req("SE-02")
def test_a_person_signs_in_with_the_provider_and_gets_mapped_roles(
    engines: tuple[Engine, Engine],
) -> None:
    sso = Sso(engines)
    saved = sso.configure(client_secret=SECRET, scopes=["groups"])
    assert saved.status_code == 200, saved.text
    view = saved.json()
    assert view["has_client_secret"]
    assert "client_secret" not in view
    assert view["redirect_uri"] == REDIRECT
    sso.provider.client_secret = SECRET
    first = sso.me(sso.login(groups=["tlo-planners", "tlo-loaders", "other"]))
    roles = {(r["role"], r["site_id"]) for r in first["roles"]}
    assert roles == {("planner", None), ("loader", str(sso.site))}
    # The directory decides at every login: a removed group removes its role; same account.
    again = sso.me(sso.login(groups=["tlo-loaders"]))
    assert again["user_id"] == first["user_id"]
    assert {(r["role"], r["site_id"]) for r in again["roles"]} == {("loader", str(sso.site))}
    # Nothing about the person is stored: a pseudonymous key and login only.
    ((login, password, key),) = sso.rows(
        "SELECT login, password_hash, sso_key FROM users "
        "WHERE tenant_id = :t AND sso_key IS NOT NULL")  # fmt: skip
    assert password is None
    assert key == sso_key(ISSUER, "alice-sub")
    assert login == f"sso.{key[:40]}"
    assert "alice" not in login
    # The secret is stored encrypted, and neither it nor the key reaches the audit trail.
    ((sealed,),) = sso.rows("SELECT client_secret_enc FROM oidc_providers WHERE tenant_id = :t")
    assert SECRET.encode() not in bytes(sealed)
    audit = sso.rows("SELECT coalesce(new_data::text, '') || coalesce(old_data::text, '') "
                     "FROM audit_entries WHERE tenant_id = :t")  # fmt: skip
    text_of_audit = " ".join(str(row[0]) for row in audit)
    assert "client_secret_enc" not in text_of_audit
    assert key not in text_of_audit
    assert "sso_key" not in text_of_audit
    assert any("oidc_providers" in str(row) for row in sso.rows(
        "SELECT table_name FROM audit_entries WHERE tenant_id = :t"))  # fmt: skip


@pytest.mark.req("IN-10")
@pytest.mark.req("SE-02")
def test_an_unmapped_person_gets_no_role_and_no_session(engines: tuple[Engine, Engine]) -> None:
    sso = Sso(engines)
    assert sso.configure().status_code == 200
    refused = sso.login(subject="bob-sub", groups=["marketing"])
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "no_role"
    assert sso.rows("SELECT id FROM users WHERE tenant_id = :t AND sso_key IS NOT NULL") == []
    # A person who had roles and lost every mapped group loses roles and open sessions.
    signed_in = sso.login(subject="carol-sub")
    token = signed_in.json()["token"]
    assert sso.login(subject="carol-sub", groups=[]).status_code == 403
    me = sso.client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 401
    assert sso.rows("SELECT r.id FROM role_assignments r JOIN users u ON u.id = r.user_id "
                    "WHERE u.tenant_id = :t AND u.sso_key IS NOT NULL") == []  # fmt: skip


@pytest.mark.req("SE-02")
def test_state_works_once_and_must_not_be_expired(engines: tuple[Engine, Engine]) -> None:
    sso = Sso(engines)
    assert sso.configure().status_code == 200
    started, verifier = sso.start()
    code, state = sso.provider.authorize(started.json()["authorization_url"])
    body = {"state": state, "code": code, "code_verifier": verifier}
    assert sso.client.post("/v1/auth/oidc/callback", json=body).status_code == 200
    replay = sso.client.post("/v1/auth/oidc/callback", json=body)
    assert replay.status_code == 401
    assert replay.json()["error"]["message"] == "the sign-in could not be completed"
    started, verifier = sso.start()
    code, state = sso.provider.authorize(started.json()["authorization_url"])
    sso.rows("UPDATE oidc_login_requests SET expires_at = now() - interval '1 second' "
             "WHERE tenant_id = :t RETURNING id")  # fmt: skip
    late = {"state": state, "code": code, "code_verifier": verifier}
    assert sso.client.post("/v1/auth/oidc/callback", json=late).status_code == 401
    forged = {"state": f"{sso.tenant.id}.forged", "code": "c", "code_verifier": verifier}
    assert sso.client.post("/v1/auth/oidc/callback", json=forged).status_code == 401
    for bad_state in ("no-dot", "not-a-uuid.x", f"{sso.tenant.id}."):
        answer = sso.client.post("/v1/auth/oidc/callback",
                                 json={**forged, "state": bad_state})  # fmt: skip
        assert answer.status_code == 401
    # Only hashes are stored: the state itself is nowhere in the table.
    started, _ = sso.start()
    stored = " ".join(str(r) for r in sso.rows("SELECT * FROM oidc_login_requests "
                                               "WHERE tenant_id = :t"))  # fmt: skip
    assert started.json()["state"].split(".")[1] not in stored


@pytest.mark.req("SE-02")
def test_pkce_nonce_and_issuer_are_verified(engines: tuple[Engine, Engine]) -> None:
    sso = Sso(engines)
    assert sso.configure().status_code == 200
    # A verifier that does not match the stored challenge is refused before the provider.
    started, _ = sso.start()
    code, state = sso.provider.authorize(started.json()["authorization_url"])
    calls = len(sso.provider.requests)
    wrong = {"state": state, "code": code, "code_verifier": secrets.token_urlsafe(32)}
    assert sso.client.post("/v1/auth/oidc/callback", json=wrong).status_code == 401
    assert len(sso.provider.requests) == calls
    # The provider's token carries another nonce (an injected token): refused.
    sso.provider.token_changes = {"nonce": "attacker-nonce"}
    assert sso.login().status_code == 401
    sso.provider.token_changes = {"aud": "another-client"}
    assert sso.login().status_code == 401
    sso.provider.token_changes = {}
    # RFC 9207: an answer that names another issuer is refused (mix-up).
    assert sso.login(iss="https://evil.example.com").status_code == 401
    assert sso.login(iss=ISSUER).status_code == 200
    # A malformed verifier never reaches the service.
    started, _ = sso.start()
    assert sso.client.post("/v1/auth/oidc/callback", json={
        "state": started.json()["state"], "code": "c", "code_verifier": "short"}
    ).status_code == 422  # fmt: skip


@pytest.mark.req("SE-02")
def test_rotated_provider_keys_are_fetched_again(engines: tuple[Engine, Engine]) -> None:
    sso = Sso(engines)
    assert sso.configure().status_code == 200
    assert sso.login().status_code == 200  # keys cached
    sso.provider.private, sso.provider.kid = OTHER, "k2"
    assert sso.login().status_code == 200


@pytest.mark.req("SE-02")
def test_sso_accounts_cannot_use_the_password_login(engines: tuple[Engine, Engine]) -> None:
    sso = Sso(engines)
    assert sso.configure().status_code == 200
    assert sso.login().status_code == 200
    login = f"sso.{sso_key(ISSUER, 'alice-sub')[:40]}"
    answer = sso.client.post("/v1/auth/login", json={
        "tenant": str(sso.tenant.id), "login": login, "password": "x" * 12})  # fmt: skip
    assert answer.status_code == 401
    with pytest.raises(Exception, match="ck_users_one_sign_in"):
        sso.rows("UPDATE users SET password_hash = 'x' WHERE sso_key IS NOT NULL "
                 "AND tenant_id = :t RETURNING id")  # fmt: skip
    # An account switched off in TLO stays off, whatever the provider says.
    sso.rows("UPDATE users SET active = false WHERE sso_key IS NOT NULL AND tenant_id = :t "
             "RETURNING id")  # fmt: skip
    assert sso.login().status_code == 401


@pytest.mark.req("SE-02")
def test_only_tenant_wide_administrators_manage_the_provider(
    engines: tuple[Engine, Engine],
) -> None:
    sso = Sso(engines)
    assert sso.client.get("/v1/auth/oidc/config", headers=sso.admin).status_code == 404
    planner = sso.tenant.user("planner1", "planner")
    created = sso.client.post("/v1/users", headers=sso.admin, json={
        "login": "siteadmin", "password": sso.tenant.password,
        "roles": [{"role": "admin", "site_id": str(sso.site)}]})  # fmt: skip
    assert created.status_code == 201, created.text
    site_admin = sso.tenant.sign_in("siteadmin")  # T21: an administrator of one site only
    valid = {"issuer": ISSUER, "client_id": CLIENT, "role_claim": "groups",
             "rules": [{"value": "tlo-planners", "role": "admin"}]}  # fmt: skip
    for headers in (planner, site_admin):
        for method in ("get", "put", "delete"):
            extra = {"json": valid} if method == "put" else {}
            answer = getattr(sso.client, method)("/v1/auth/oidc/config", headers=headers,
                                                 **extra)  # fmt: skip
            assert answer.status_code == 403, (method, answer.status_code)
    assert sso.configure().status_code == 200
    shown = sso.client.get("/v1/auth/oidc/config", headers=sso.admin).json()
    assert shown["issuer"] == ISSUER
    assert not shown["has_client_secret"]
    assert sso.client.delete("/v1/auth/oidc/config", headers=sso.admin).status_code == 204
    assert sso.client.delete("/v1/auth/oidc/config", headers=sso.admin).status_code == 404
    started, _ = sso.start()
    assert started.status_code == 404


@pytest.mark.req("SE-02")
def test_provider_settings_are_validated(engines: tuple[Engine, Engine]) -> None:
    sso = Sso(engines)
    unknown_site = sso.configure(rules=[{"value": "g", "role": "admin",
                                         "site_id": str(uuid.uuid4())}])  # fmt: skip
    assert unknown_site.status_code == 422
    assert unknown_site.json()["error"]["details"][0]["path"] == "rules"
    sso.provider.discovery_changes = {"issuer": "https://evil.example.com"}
    mismatch = sso.configure()
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["details"][0]["path"] == "issuer"
    sso.provider.discovery_changes = {}
    assert sso.configure(issuer="http://idp.example.com").status_code == 422
    assert sso.configure(rules=[]).status_code == 422
    # The secret is kept when the request leaves it out, removed with null.
    assert sso.configure(client_secret=OTHER_SECRET).json()["has_client_secret"]
    assert sso.configure().json()["has_client_secret"]
    assert not sso.configure(client_secret=None).json()["has_client_secret"]
    no_key = Sso(engines, oidc_secret_key=None)
    refused = no_key.configure(client_secret=OTHER_SECRET)
    assert refused.status_code == 422
    assert refused.json()["error"]["details"][0]["path"] == "client_secret"
    assert no_key.configure().status_code == 200  # a public client needs no key


@pytest.mark.req("SE-02")
def test_sso_is_off_without_a_redirect_address_or_provider(
    engines: tuple[Engine, Engine],
) -> None:
    off = Sso(engines, oidc_redirect_uri=None)
    started, _ = off.start()
    assert started.status_code == 503
    on = Sso(engines)
    started, _ = on.start()
    assert started.status_code == 404  # no provider for this company
    assert on.configure(enabled=False).status_code == 200
    started, _ = on.start()
    assert started.status_code == 404
    other_tenant = on.client.post("/v1/auth/oidc/start", json={
        "tenant": str(uuid.uuid4()), "code_challenge": "a" * 43})  # fmt: skip
    assert other_tenant.status_code == 404


@pytest.mark.req("SE-02")
def test_login_starts_are_limited_per_tenant(engines: tuple[Engine, Engine]) -> None:
    from tlo_api.auth.sso_accounts import StartWindow

    sso = Sso(engines)
    sso.client.app.state.oidc._starts = StartWindow(5)  # type: ignore[attr-defined]
    assert sso.configure().status_code == 200
    answers = [sso.start()[0].status_code for _ in range(6)]
    assert answers == [200] * 5 + [429]


@pytest.mark.req("SE-02")
def test_an_unreachable_provider_is_reported_without_details(
    engines: tuple[Engine, Engine],
) -> None:
    sso = Sso(engines)
    assert sso.configure().status_code == 200
    sso.provider.issuer = "https://moved.example.com"  # discovery now answers 404 ...
    client = sso.client.app.state.oidc.client  # type: ignore[attr-defined]
    client._discovery.clear()
    started, _ = sso.start()
    assert started.status_code == 503
    assert started.json()["error"]["message"] == "the identity provider cannot be reached"


@pytest.mark.req("SE-02")
def test_a_provider_down_at_the_callback_gives_503_not_a_refusal(
    engines: tuple[Engine, Engine],
) -> None:
    sso = Sso(engines)
    assert sso.configure().status_code == 200
    started, verifier = sso.start()
    code, state = sso.provider.authorize(started.json()["authorization_url"])
    original = sso.provider.fetch

    def down(method: str, url: str, *rest: Any) -> Answer:
        if url.endswith("/token"):
            raise ProviderError("timeout", "the provider did not answer in time", transient=True)
        return original(method, url, *rest)

    client = sso.client.app.state.oidc.client  # type: ignore[attr-defined]
    client.fetch = down
    answer = sso.client.post("/v1/auth/oidc/callback", json={
        "state": state, "code": code, "code_verifier": verifier})  # fmt: skip
    assert answer.status_code == 503
    assert answer.headers["Retry-After"] == "30"
    client.fetch = original
    assert sso.login().status_code == 200  # a new sign-in works


@pytest.mark.req("SE-02")
def test_the_provider_must_send_iss_when_it_says_it_does(engines: tuple[Engine, Engine]) -> None:
    sso = Sso(engines, FakeProvider(discovery_changes={
        "authorization_response_iss_parameter_supported": True}))  # fmt: skip
    assert sso.configure().status_code == 200
    assert sso.login().status_code == 401  # RFC 9207 §2.4: iss missing
    assert sso.login(iss=ISSUER).status_code == 200


@pytest.mark.req("SE-02")
def test_sso_login_names_are_reserved(engines: tuple[Engine, Engine]) -> None:
    sso = Sso(engines)
    key = sso_key(ISSUER, "alice-sub")
    for login in (f"sso.{key[:40]}", "SSO.admin"):
        created = sso.client.post("/v1/users", headers=sso.admin, json={
            "login": login, "password": sso.tenant.password,
            "roles": [{"role": "planner"}]})  # fmt: skip
        assert created.status_code == 422, login
    # A clash made another way (an old account) refuses the sign-in, never a 500.
    assert sso.configure().status_code == 200
    sso.tenant.user("old.account", "planner")
    with sso.owner.begin() as connection:
        connection.execute(text("UPDATE users SET login = :l WHERE tenant_id = :t "
                                "AND login = 'old.account'"),
                           {"l": f"sso.{key[:40]}", "t": sso.tenant.id})  # fmt: skip
    assert sso.login().status_code == 401


@pytest.mark.req("SE-02")
def test_secret_problems_and_busy_callbacks(engines: tuple[Engine, Engine]) -> None:
    from tlo_api.auth.secret_box import SecretBox as Box

    sso = Sso(engines)
    assert sso.configure(client_secret=SECRET).status_code == 200
    sso.provider.client_secret = SECRET
    service = sso.client.app.state.oidc  # type: ignore[attr-defined]
    box = service.box
    service.box = None  # the server lost TLO_OIDC_SECRET_KEY
    assert sso.login().status_code == 401
    service.box = Box("o" * 40)  # another key: the sealed secret cannot be read
    assert sso.login().status_code == 401
    service.box = box
    assert sso.login().status_code == 200
    import threading

    service._slots = threading.BoundedSemaphore(1)
    service._slots.acquire()
    started, verifier = sso.start()
    busy = sso.client.post("/v1/auth/oidc/callback", json={
        "state": started.json()["state"], "code": "c", "code_verifier": verifier})  # fmt: skip
    assert busy.status_code == 503


def test_quiet_tenants_are_forgotten_by_the_start_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    from tlo_api.auth import sso_accounts

    monkeypatch.setattr(sso_accounts, "_MAX_WINDOWS", 3)
    window = sso_accounts.StartWindow(5)
    tenants = [uuid.uuid4() for _ in range(4)]
    for tenant in tenants:
        assert window.take(tenant)
    assert len(window.seen) == 4  # all recent
    for deque_ in window.seen.values():
        deque_[0] -= 120
    assert window.take(uuid.uuid4())
    assert len(window.seen) == 1
