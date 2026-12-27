"""OpenID Connect protocol pieces: PKCE, ID token checks, role mapping, provider client.

Plan step P2.23 (IN-10, SE-02; ADR-0054). Everything a login needs from OpenID Connect Core
1.0, RFC 7636 (PKCE) and RFC 9700 (OAuth 2.0 security best current practice), with no
framework or database code: :mod:`tlo_api.auth.oidc_service` drives a login with these.

- :func:`pkce_challenge` computes the S256 challenge of a verifier (RFC 7636 §4.2).
- :func:`verify_id_token` refuses an ID token unless every check of ADR-0054 passes:
  signature with a key of the provider chosen by ``kid``, an asymmetric algorithm that fits
  the key, issuer, audience and ``azp``, expiry and age, nonce, subject.
- :func:`claim_values` and :func:`map_roles` turn a claim of the token into TLO roles.
- :class:`OidcClient` reads the provider's discovery document and keys (cached) and redeems a
  code, through :mod:`tlo_api.outbound` (pinned addresses, deadline, no redirects).

Example:
    >>> pkce_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")
    'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM'
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import http.client
import json
import logging
import re
import threading
import time
import uuid
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import quote, urlencode, urlsplit

import jwt

from tlo_api.auth.principal import Grant, Role
from tlo_api.outbound import Answer, LookupBusyError, LookupPool, exchange
from tlo_api.webhooks.targets import (
    Resolver,
    TargetError,
    parse_target,
    pinned_address,
    system_resolver,
)

__all__ = [
    "ALGORITHMS",
    "VERIFIER_PATTERN",
    "Discovery",
    "IdTokenError",
    "KeySet",
    "OidcClient",
    "OidcError",
    "ProviderError",
    "RoleRule",
    "TokenRefusedError",
    "UnknownKeyError",
    "authorization_url",
    "claim_values",
    "digest",
    "map_roles",
    "pkce_challenge",
    "sso_key",
    "verify_id_token",
]

_LOG: Final = logging.getLogger("tlo_api.auth.oidc")

#: Signature algorithms accepted for ID tokens: asymmetric only, never ``none`` or ``HS*``
#: (an HMAC keyed with the client secret would let anyone holding it mint tokens).
ALGORITHMS: Final = frozenset({"RS256", "RS384", "RS512", "PS256", "PS384", "PS512",
                               "ES256", "ES384", "ES512"})  # fmt: skip
#: The key type (and curve) each algorithm needs.
_KEY_TYPES: Final = {"RS": ("RSA", None), "PS": ("RSA", None)}
_CURVES: Final = {"ES256": "P-256", "ES384": "P-384", "ES512": "P-521"}

#: A PKCE verifier: 43 to 128 unreserved characters (RFC 7636 §4.1).
VERIFIER_PATTERN: Final = r"^[A-Za-z0-9._~-]{43,128}$"

#: Clock difference tolerated between TLO and the provider (s).
LEEWAY_S: Final = 60
#: Oldest ID token accepted (s): it comes straight from the token endpoint.
MAX_TOKEN_AGE_S: Final = 600
#: Longest ``sub`` accepted (OpenID Connect Core §2: at most 255 ASCII characters).
MAX_SUBJECT: Final = 255
#: Largest discovery document, key set or token answer read (bytes).
MAX_DOCUMENT: Final = 1_048_576
#: How long a discovery document and a key set are reused (s).
CACHE_S: Final = 3600.0
#: Least time between two key set fetches of one provider for an unknown ``kid`` (s).
REFRESH_EVERY_S: Final = 60.0
#: Providers kept in the caches before they are emptied.
_MAX_CACHED: Final = 1000
#: How long a provider's resolved addresses are reused (s): logins at a shift start then do
#: not each wait for a lookup. The addresses are checked again at every use.
_ADDRESSES_S: Final = 60.0
#: The sign-in's own lookup threads, apart from the webhooks' (T33): a slow receiver's name
#: server cannot block sign-ins. Two lookups per tenant, so one slow lookup does not block
#: the next person.
_LOOKUPS: Final = LookupPool("tlo-oidc-dns", threads=4, per_owner=2)
#: The end of the current sign-in step (monotonic s), set by :meth:`OidcClient.deadline`.
_DEADLINE: ContextVar[float | None] = ContextVar("tlo_oidc_deadline", default=None)


class OidcError(Exception):
    """A login cannot go on; ``code`` is a short reason for the log (never token content)."""

    def __init__(self, code: str, message: str = "") -> None:
        """Keep the short ``code`` and an optional ``message`` for administrators."""
        super().__init__(message or code)
        self.code = code


class ProviderError(OidcError):
    """The provider could not be reached or answered something unusable.

    ``transient`` marks what may work in a moment (busy lookup, timeout, network, HTTP 5xx):
    the API then answers 503 so the person tries again, not a refusal.
    """

    def __init__(self, code: str, message: str = "", *, transient: bool = False) -> None:
        """Keep the code, the message and whether the problem may pass."""
        super().__init__(code, message)
        self.transient = transient


class TokenRefusedError(OidcError):
    """The token endpoint refused the code (expired, used, wrong verifier or client)."""


class IdTokenError(OidcError):
    """The ID token failed a check."""


class UnknownKeyError(IdTokenError):
    """The ID token names a key the cached key set does not hold."""


@dataclass(frozen=True)
class Discovery:
    """The parts of a provider's discovery document a login needs."""

    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    #: The provider says it adds ``iss`` to the authorization response (RFC 9207 §3).
    iss_parameter: bool = False


@dataclass(frozen=True)
class KeySet:
    """A provider's signing keys, each with the JWK it was built from.

    The JWK is kept so that the key type, curve and ``alg`` checks read the provider's own
    data, not a private attribute of the JWT library.
    """

    entries: tuple[tuple[Mapping[str, Any], jwt.PyJWK], ...]

    @classmethod
    def from_dict(cls, document: Mapping[str, Any]) -> KeySet:
        """The usable keys of a JWK Set document (RFC 7517 §5); others are skipped.

        Raises:
            ValueError: If no key is usable.
        """
        raw_keys = document.get("keys")
        entries = []
        for raw in raw_keys if isinstance(raw_keys, list) else []:
            if not isinstance(raw, dict):
                continue
            try:
                entries.append((dict(raw), jwt.PyJWK(raw)))
            except (jwt.PyJWKError, jwt.InvalidKeyError, ValueError, TypeError, KeyError):
                continue  # a key type this library cannot use: never chosen, as in PyJWKSet
        if not entries:
            raise ValueError("no usable key")
        return cls(tuple(entries))


@dataclass(frozen=True)
class RoleRule:
    """A claim value that grants a role, with a site and a customer (ADR-0056).

    ``site_id`` null means every site, ``customer_id`` null every customer and the records
    without one.
    """

    value: str
    role: Role
    site_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None


def digest(text: str) -> str:
    """SHA-256 of ``text`` in hex: how states and nonces are stored."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sso_key(issuer: str, subject: str) -> str:
    """The pseudonymous key of a person at a provider: SHA-256 of issuer, line break, subject.

    Neither the issuer nor the subject can hold a line break that would make two pairs
    collide (``sub`` is checked; the issuer is a URL in printable ASCII).
    """
    return digest(f"{issuer}\n{subject}")


def pkce_challenge(verifier: str) -> str:
    """The S256 challenge of a PKCE verifier: base64url of its SHA-256, no padding."""
    raw = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def authorization_url(
    discovery: Discovery,
    *,
    client_id: str,
    redirect_uri: str,
    scopes: Sequence[str],
    state: str,
    nonce: str,
    challenge: str,
) -> str:
    """The address the browser is sent to: the code flow with PKCE (OIDC Core §3.1.2.1).

    ``openid`` is always the first scope; duplicates are dropped.
    """
    wanted = list(dict.fromkeys(["openid", *scopes]))
    query = urlencode({"response_type": "code", "client_id": client_id,
                       "redirect_uri": redirect_uri, "scope": " ".join(wanted),
                       "state": state, "nonce": nonce, "code_challenge": challenge,
                       "code_challenge_method": "S256"})  # fmt: skip
    endpoint = discovery.authorization_endpoint
    return f"{endpoint}{'&' if urlsplit(endpoint).query else '?'}{query}"


def claim_values(claims: Mapping[str, Any], path: str) -> list[str]:
    """The string values of a claim: the claim named ``path``, else the dotted path in it.

    A name such as ``https://example.com/roles`` (namespaced claims) is looked up whole
    first; ``realm_access.roles`` walks into nested objects. A string gives one value, a list
    its strings; any other type gives nothing (a claim of another shape grants nothing).

    Example:
        >>> claim_values({"realm_access": {"roles": ["a", 1, "b"]}}, "realm_access.roles")
        ['a', 'b']
    """
    node: Any = claims.get(path)
    if node is None:
        node = claims
        for part in path.split("."):
            node = node.get(part) if isinstance(node, Mapping) else None
    if isinstance(node, str):
        return [node]
    if isinstance(node, list):
        return [value for value in node if isinstance(value, str)]
    return []


def map_roles(values: Iterable[str], rules: Iterable[RoleRule]) -> frozenset[Grant]:
    """The roles the claim values grant; values without a rule grant nothing.

    Example:
        >>> map_roles(["tlo-planners", "other"], [RoleRule("tlo-planners", Role.PLANNER)])
        frozenset({Grant(role=<Role.PLANNER: 'planner'>, site_id=None, customer_id=None)})
    """
    present = set(values)
    return frozenset(Grant(rule.role, rule.site_id, rule.customer_id)
                     for rule in rules if rule.value in present)  # fmt: skip


def _key_for(header: Mapping[str, Any], keys: KeySet) -> tuple[Mapping[str, Any], jwt.PyJWK]:
    """The provider key that signed the token: by ``kid``, else the only signing key."""
    kid = header.get("kid")
    candidates = [(raw, key) for raw, key in keys.entries if raw.get("use") in (None, "sig")]
    if isinstance(kid, str):
        matching = [entry for entry in candidates if entry[0].get("kid") == kid]
        if not matching:
            raise UnknownKeyError("unknown_key")
        return matching[0]
    if len(candidates) != 1:
        raise IdTokenError("no_key_id")  # several keys and no kid: refuse rather than guess
    return candidates[0]


def _fits(alg: str, jwk: Mapping[str, Any]) -> bool:
    """True if the key ``jwk`` may verify ``alg``: right key type and curve, its own ``alg``.

    The library would also verify an RS256 signature with a key published for PS256, or an
    ES384 signature with a P-256 key it was handed; the provider's JWK says what each key is
    for, so a token signed for another purpose is refused (RFC 8725 §3.1).
    """
    declared = jwk.get("alg")
    if declared is not None and declared != alg:
        return False
    if alg in _CURVES:
        return jwk.get("kty") == "EC" and jwk.get("crv") == _CURVES[alg]
    kty, _ = _KEY_TYPES[alg[:2]]
    return jwk.get("kty") == kty


def verify_id_token(token: str, keys: KeySet, *, issuer: str, client_id: str,
                    nonce_hash: str, now: float | None = None) -> dict[str, Any]:  # fmt: skip
    """The claims of an ID token that passes every check of ADR-0054.

    Args:
        token: The compact JWS from the token endpoint.
        keys: The provider's key set.
        issuer: The configured issuer (exact match).
        client_id: The client id (must be in ``aud``; ``azp`` when there are several).
        nonce_hash: SHA-256 (hex) of the nonce sent with the authorization request.
        now: Unix time for the age checks (tests); the current time when None.

    Returns:
        The claims.

    Raises:
        UnknownKeyError: If the token names a key the set does not hold (fetch it again).
        IdTokenError: If any other check fails.
    """
    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError:
        raise IdTokenError("malformed") from None
    alg = header.get("alg")
    if alg not in ALGORITHMS:
        raise IdTokenError("algorithm_refused")
    raw, key = _key_for(header, keys)
    if not _fits(alg, raw):
        raise IdTokenError("key_mismatch")
    try:
        claims: dict[str, Any] = jwt.decode(
            token, key.key, algorithms=[alg], audience=client_id, issuer=issuer,
            leeway=LEEWAY_S, options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"],
                                      "strict_aud": False})  # fmt: skip
    except jwt.InvalidTokenError as error:
        raise IdTokenError(type(error).__name__) from None
    moment = time.time() if now is None else now
    issued = claims["iat"]
    if not isinstance(issued, int | float) or issued > moment + LEEWAY_S:
        raise IdTokenError("issued_in_future")
    if issued < moment - MAX_TOKEN_AGE_S:
        raise IdTokenError("too_old")
    audience = claims["aud"]
    several = isinstance(audience, list) and len(audience) > 1
    azp = claims.get("azp")
    if (several or azp is not None) and azp != client_id:
        raise IdTokenError("azp_mismatch")
    nonce = claims["nonce"]
    if not isinstance(nonce, str) or not hmac.compare_digest(digest(nonce), nonce_hash):
        raise IdTokenError("nonce_mismatch")
    subject = claims["sub"]
    if (not isinstance(subject, str) or not 0 < len(subject) <= MAX_SUBJECT
            or not subject.isprintable()):  # fmt: skip
        raise IdTokenError("subject_invalid")
    return claims


#: Sends one request: (method, url, headers, body, owner) -> answer. Injected by tests.
Fetch = Callable[[str, str, Mapping[str, str], bytes | None, str], Answer]

_ENDPOINTS: Final = ("authorization_endpoint", "token_endpoint", "jwks_uri")
_ERROR_CODE: Final = re.compile(r"^[a-z_]{1,40}$")
_REFUSED: Final = "the address must be a public https:// address whose name resolves"


class OidcClient:
    """Talks to identity providers: discovery and keys (cached), code redemption.

    Thread-safe. Every request goes through :func:`tlo_api.outbound.exchange` to an address
    checked like a webhook target (``https://``, public, pinned), unless the operator allowed
    ``http://`` (development) or listed the host as private (a self-hosted provider).
    """

    def __init__(self, *, timeout_s: float, allow_http: bool = False,
                 private_hosts: Collection[str] = (), resolver: Resolver = system_resolver,
                 fetch: Fetch | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:  # fmt: skip
        """Use ``timeout_s`` per request; ``resolver``, ``fetch`` and ``clock`` for tests."""
        self.timeout_s, self.allow_http = timeout_s, allow_http
        self.private_hosts = frozenset(host.lower() for host in private_hosts)
        self.resolver, self.clock = resolver, clock
        self.fetch: Fetch = fetch or self._fetch
        self._lock = threading.Lock()
        self._discovery: dict[str, tuple[float, Discovery]] = {}
        self._keys: dict[str, tuple[float, KeySet]] = {}
        self._refreshed: dict[str, float] = {}
        self._addresses: dict[str, tuple[float, Sequence[str]]] = {}

    @contextlib.contextmanager
    def deadline(self, seconds: float) -> Iterator[None]:
        """Let the requests made inside take ``seconds`` in all, not each ``timeout_s``.

        A callback makes up to four provider requests; one deadline keeps them within the
        time the web app waits, so no session is opened for an answer nobody receives.
        """
        token = _DEADLINE.set(time.monotonic() + seconds)
        try:
            yield
        finally:
            _DEADLINE.reset(token)

    def _wait(self) -> float:
        """The time the next request may take: ``timeout_s``, or less near the deadline."""
        end = _DEADLINE.get()
        if end is None:
            return self.timeout_s
        left = end - time.monotonic()
        if left <= 0:
            raise ProviderError("timeout", "the provider did not answer in time", transient=True)
        return min(self.timeout_s, left)

    def _resolve(self, host: str, port: int, wait: float, owner: str) -> Sequence[str]:
        """The addresses of ``host``, reused for :data:`_ADDRESSES_S` (checked by the caller)."""
        key = f"{host}:{port}"
        with self._lock:
            hit = self._addresses.get(key)
            if hit is not None and self.clock() - hit[0] < _ADDRESSES_S:
                return hit[1]
        found = _LOOKUPS.resolve(self.resolver, host, port, wait, owner)
        self._store(self._addresses, key, found)
        return found

    def check_address(self, url: str) -> None:
        """Refuse an address the client would not call.

        Raises:
            ProviderError: With the reason.
        """
        try:
            parse_target(url, allow_http=self.allow_http, private_hosts=self.private_hosts)
        except TargetError:
            raise ProviderError("address_refused", _REFUSED) from None

    def _fetch(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None,
               owner: str) -> Answer:  # fmt: skip
        try:
            target = parse_target(url, allow_http=self.allow_http,
                                  private_hosts=self.private_hosts)  # fmt: skip
            found = self._resolve(target.host, target.port, self._wait(), owner)
            address = pinned_address(target, lambda _h, _p: found,
                                     private_hosts=self.private_hosts)  # fmt: skip
        except TargetError:
            # One message for "does not resolve" and "not public": the answer to an
            # administrator must not tell which internal names exist (T32).
            raise ProviderError("address_refused", _REFUSED) from None
        except LookupBusyError:
            raise ProviderError("lookup_busy", "the provider's name could not be looked up now",
                                transient=True) from None  # fmt: skip
        except TimeoutError:
            raise ProviderError("timeout", "the provider did not answer in time",
                                transient=True) from None  # fmt: skip
        try:
            return exchange(target, address, method, headers, body, self._wait(),
                            MAX_DOCUMENT + 1)  # fmt: skip
        except TimeoutError:
            raise ProviderError("timeout", "the provider did not answer in time",
                                transient=True) from None  # fmt: skip
        except (OSError, http.client.HTTPException, ValueError) as error:  # network, TLS
            _LOG.info("provider request failed", extra={"error": type(error).__name__})
            raise ProviderError("unreachable", "the provider could not be reached",
                                transient=True) from None  # fmt: skip

    def _json(self, answer: Answer, what: str) -> dict[str, Any]:
        if len(answer.body) > MAX_DOCUMENT:
            raise ProviderError("too_large", f"the {what} is larger than 1 MiB")
        try:
            data = json.loads(answer.body)
        except (ValueError, UnicodeDecodeError):
            raise ProviderError("not_json", f"the {what} is not JSON") from None
        if not isinstance(data, dict):
            raise ProviderError("not_json", f"the {what} is not a JSON object")
        return data

    def _cached[T](self, cache: dict[str, tuple[float, T]], key: str) -> T | None:
        with self._lock:
            hit = cache.get(key)
            if hit is not None and self.clock() - hit[0] < CACHE_S:
                return hit[1]
        return None

    def _store[T](self, cache: dict[str, tuple[float, T]], key: str, value: T) -> None:
        with self._lock:
            if len(cache) >= _MAX_CACHED:
                cache.clear()
            cache[key] = (self.clock(), value)

    def discover(self, issuer: str, owner: str = "", *, fresh: bool = False) -> Discovery:
        """The provider's discovery document (cached for an hour; ``fresh`` reads it again).

        Raises:
            ProviderError: If it cannot be read, its issuer differs from ``issuer`` (OIDC
                Discovery §4.3), an endpoint is refused, or S256 is not supported.
        """
        cached = None if fresh else self._cached(self._discovery, issuer)
        if cached is not None:
            return cached
        url = issuer.rstrip("/") + "/.well-known/openid-configuration"
        answer = self.fetch("GET", url, {"Accept": "application/json"}, None, owner)
        if answer.status != 200:
            status = answer.status
            message = f"the discovery document answered HTTP {status}"
            raise ProviderError("discovery_status", message, transient=status >= 500)
        document = self._json(answer, "discovery document")
        if document.get("issuer") != issuer:
            raise ProviderError("issuer_mismatch",
                                "the issuer in the discovery document differs from the "
                                "configured issuer")  # fmt: skip
        endpoints = [document.get(name) for name in _ENDPOINTS]
        for name, value in zip(_ENDPOINTS, endpoints, strict=True):
            if not isinstance(value, str):
                raise ProviderError("endpoint_missing", f"the discovery document has no {name}")
            self.check_address(value)
        # Many providers support S256 without listing it, so only a list without it refuses.
        methods = document.get("code_challenge_methods_supported")
        if isinstance(methods, list) and "S256" not in methods:
            raise ProviderError("no_pkce", "the provider does not support PKCE with S256")
        iss_parameter = document.get("authorization_response_iss_parameter_supported") is True
        authorize, token, jwks = (str(value) for value in endpoints)
        found = Discovery(issuer, authorize, token, jwks, iss_parameter=iss_parameter)
        self._store(self._discovery, issuer, found)
        return found

    def document(self, url: str, owner: str = "") -> bytes:
        """A provider document by URL, not cached: SAML metadata (P2.24, ADR-0055).

        The same address rules, deadline and size limit (1 MiB) as every provider request.

        Raises:
            ProviderError: If it cannot be read, or the answer is not HTTP 200.
        """
        accept = "application/samlmetadata+xml, application/xml, text/xml"
        answer = self.fetch("GET", url, {"Accept": accept}, None, owner)
        if answer.status != 200:
            status = answer.status
            raise ProviderError("document_status", f"the address answered HTTP {status}",
                                transient=status >= 500)  # fmt: skip
        if len(answer.body) > MAX_DOCUMENT:
            raise ProviderError("too_large", "the document is larger than 1 MiB")
        return answer.body

    def keys(self, discovery: Discovery, owner: str = "", *, refresh: bool = False
             ) -> KeySet:  # fmt: skip
        """The provider's signing keys (cached for an hour).

        With ``refresh`` (a token named an unknown key) they are fetched again, at most once
        per :data:`REFRESH_EVERY_S` and key set address; within that time the cached set is
        returned.

        Raises:
            ProviderError: If the key set cannot be read or holds no usable key.
        """
        uri = discovery.jwks_uri
        if refresh:
            with self._lock:
                last = self._refreshed.get(uri)
                allowed = last is None or self.clock() - last >= REFRESH_EVERY_S
                if allowed:
                    self._refreshed[uri] = self.clock()
            if not allowed:
                refresh = False
        cached = None if refresh else self._cached(self._keys, uri)
        if cached is not None:
            return cached
        answer = self.fetch("GET", uri, {"Accept": "application/json"}, None, owner)
        if answer.status != 200:
            raise ProviderError("keys_status", f"the key set answered HTTP {answer.status}",
                                transient=answer.status >= 500)  # fmt: skip
        document = self._json(answer, "key set")
        try:
            found = KeySet.from_dict(document)
        except ValueError:
            raise ProviderError("keys_unusable", "the key set holds no usable key") from None
        self._store(self._keys, uri, found)
        return found

    def redeem(self, discovery: Discovery, *, client_id: str, client_secret: str | None,
               code: str, verifier: str, redirect_uri: str, owner: str = "") -> str:  # fmt: skip
        """Exchange an authorization code for an ID token (OIDC Core §3.1.3).

        With a secret the client authenticates with ``client_secret_basic`` (both parts
        form-encoded, RFC 6749 §2.3.1); without one it is a public client sending
        ``client_id`` and the PKCE verifier only.

        Returns:
            The ID token (compact JWS), not yet checked.

        Raises:
            TokenRefusedError: If the token endpoint refuses the code.
            ProviderError: If it cannot be reached or answers without an ID token.
        """
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                "code_verifier": verifier}  # fmt: skip
        headers = {"Accept": "application/json",
                   "Content-Type": "application/x-www-form-urlencoded"}  # fmt: skip
        if client_secret is None:
            form["client_id"] = client_id
        else:
            pair = f"{quote(client_id, safe='')}:{quote(client_secret, safe='')}"
            headers["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
        answer = self.fetch("POST", discovery.token_endpoint, headers,
                            urlencode(form).encode("ascii"), owner)  # fmt: skip
        if answer.status != 200:
            reason = "token_refused"
            try:
                error = json.loads(answer.body).get("error")
            except (ValueError, UnicodeDecodeError, AttributeError):
                error = None
            if isinstance(error, str) and _ERROR_CODE.match(error):
                reason = error  # an RFC 6749 code such as invalid_grant: safe to log
            raise TokenRefusedError(reason)
        token = self._json(answer, "token answer").get("id_token")
        if not isinstance(token, str) or not token:
            raise ProviderError("no_id_token", "the token answer holds no ID token")
        return token
