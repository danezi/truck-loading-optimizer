"""SAML 2.0 protocol pieces: requests, metadata and the checks of an answer (P2.24; ADR-0055).

Plan step P2.24 (IN-10, SE-02). Everything a login needs from SAML 2.0 Core, Bindings and the
Web Browser SSO profile, with no framework or database code:
:mod:`tlo_api.auth.saml_service` drives a login with these.

- :func:`authn_request` and :func:`redirect_url` build the request the browser takes to the
  provider (HTTP-Redirect binding, not signed: ADR-0055).
- :func:`parse_idp_metadata` reads what TLO needs from a provider's metadata;
  :func:`sp_metadata` writes TLO's own.
- :func:`verify_response` refuses an answer unless every check of ADR-0055 passes. The XML
  signature is checked by signxml with the provider's stored certificates only; every value
  used afterwards is read from the element signxml returns as signed, never from the original
  document (the rule that defeats signature wrapping).

Errors are :class:`SamlError` with a short ``code`` for the log; a provider that says the
person cancelled or was refused raises :class:`SamlDeniedError`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final
from urllib.parse import urlencode, urlsplit
from xml.sax.saxutils import escape, quoteattr

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from lxml import etree
from signxml.algorithms import CanonicalizationMethod, DigestAlgorithm, SignatureMethod
from signxml.exceptions import InvalidInput, InvalidSignature, SignXMLException
from signxml.verifier import SignatureConfiguration, XMLVerifier

from tlo_api.auth.safe_xml import UnsafeXmlError, parse

__all__ = [
    "LEEWAY",
    "MAX_ASSERTION_AGE",
    "NAMEID_PERSISTENT",
    "Assertion",
    "IdpMetadata",
    "MetadataError",
    "SamlDeniedError",
    "SamlError",
    "authn_request",
    "parse_idp_metadata",
    "redirect_url",
    "saml_key",
    "sp_metadata",
    "verify_response",
]

SAMLP: Final = "urn:oasis:names:tc:SAML:2.0:protocol"
SAML: Final = "urn:oasis:names:tc:SAML:2.0:assertion"
MD: Final = "urn:oasis:names:tc:SAML:2.0:metadata"
DS: Final = "http://www.w3.org/2000/09/xmldsig#"
NS: Final = {"samlp": SAMLP, "saml": SAML, "md": MD, "ds": DS}

NAMEID_PERSISTENT: Final = "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent"
_BEARER: Final = "urn:oasis:names:tc:SAML:2.0:cm:bearer"
_SUCCESS: Final = "urn:oasis:names:tc:SAML:2.0:status:Success"
_POST: Final = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"
_REDIRECT: Final = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"
_PROTOCOL: Final = "urn:oasis:names:tc:SAML:2.0:protocol"

_LOG: Final = logging.getLogger("tlo_api.auth")

#: Clock difference tolerated between TLO and the provider.
LEEWAY: Final = timedelta(seconds=60)
#: Oldest assertion accepted: it comes straight from the provider's sign-in.
MAX_ASSERTION_AGE: Final = timedelta(minutes=10)
#: Longest NameID accepted (characters).
MAX_NAME_ID: Final = 256
#: Largest provider metadata accepted (bytes).
MAX_METADATA: Final = 1_048_576
#: Signing certificates kept per provider.
MAX_CERTIFICATES: Final = 10

#: Signature algorithms accepted: RSA and ECDSA with SHA-2, never SHA-1 or HMAC (ADR-0055).
_METHODS: Final = frozenset(
    {
        SignatureMethod.RSA_SHA256,
        SignatureMethod.RSA_SHA384,
        SignatureMethod.RSA_SHA512,
        SignatureMethod.ECDSA_SHA256,
        SignatureMethod.ECDSA_SHA384,
        SignatureMethod.ECDSA_SHA512,
    }
)
_DIGESTS: Final = frozenset(
    {DigestAlgorithm.SHA256, DigestAlgorithm.SHA384, DigestAlgorithm.SHA512}
)
#: The only transforms a SAML assertion signature needs (SAML Core §5.4.3, §5.4.4).
_TRANSFORMS: Final = frozenset(
    {
        "http://www.w3.org/2000/09/xmldsig#enveloped-signature",
        CanonicalizationMethod.EXCLUSIVE_XML_CANONICALIZATION_1_0.value,
    }
)
_CURVES: Final = (ec.SECP256R1, ec.SECP384R1, ec.SECP521R1)


class SamlError(Exception):
    """An answer or metadata cannot be used; ``code`` is a short reason for the log."""

    def __init__(self, code: str, message: str = "") -> None:
        """Keep the short ``code`` and an optional message for administrators."""
        super().__init__(message or code)
        self.code = code


class SamlDeniedError(SamlError):
    """The provider answered with a status other than success (cancelled or refused)."""


class MetadataError(SamlError):
    """The provider's metadata cannot be used (the message says why, for administrators)."""


@dataclass(frozen=True)
class IdpMetadata:
    """What TLO keeps of a provider's metadata."""

    entity_id: str
    sso_url: str
    #: Signing certificates, DER.
    certificates: tuple[bytes, ...]


@dataclass(frozen=True)
class Assertion:
    """The checked content of an assertion: who signed in, and what the provider says."""

    assertion_id: str
    name_id: str
    attributes: dict[str, list[str]]
    #: Until when the assertion could be used (for the replay record).
    valid_until: datetime


def saml_key(entity_id: str, name_id: str) -> str:
    """The pseudonymous key of a person at a SAML provider (ADR-0055).

    SHA-256 of ``saml:``, the entity ID, a line break and the NameID. The prefix keeps it apart
    from OpenID Connect keys, whose issuers start with ``https://``; neither value holds a line
    break (both are checked).
    """
    return hashlib.sha256(f"saml:{entity_id}\n{name_id}".encode()).hexdigest()


def _instant(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def authn_request(
    *, request_id: str, sp_entity_id: str, acs_url: str, destination: str, now: datetime
) -> bytes:
    """The AuthnRequest of a login (SAML Core §3.4.1): persistent NameID, answer by POST.

    Example:
        >>> xml = authn_request(request_id="_1", sp_entity_id="https://sp", acs_url="https://a",
        ...                     destination="https://idp/sso", now=datetime(2027, 1, 1, tzinfo=UTC))
        >>> b'ID="_1"' in xml and b"persistent" in xml
        True
    """
    return (
        f'<samlp:AuthnRequest xmlns:samlp="{SAMLP}" xmlns:saml="{SAML}" '
        f'ID={quoteattr(request_id)} Version="2.0" IssueInstant="{_instant(now)}" '
        f'Destination={quoteattr(destination)} ProtocolBinding="{_POST}" '
        f"AssertionConsumerServiceURL={quoteattr(acs_url)}>"
        f"<saml:Issuer>{escape(sp_entity_id)}</saml:Issuer>"
        f'<samlp:NameIDPolicy Format="{NAMEID_PERSISTENT}" AllowCreate="true"/>'
        f"</samlp:AuthnRequest>"
    ).encode()


def redirect_url(sso_url: str, request: bytes, relay_state: str) -> str:
    """The provider's sign-in URL with the request (HTTP-Redirect binding, Bindings §3.4.4).

    The request is DEFLATE-compressed (raw, no zlib header), base64-encoded and URL-encoded.
    """
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    deflated = compressor.compress(request) + compressor.flush()
    query = urlencode(
        {"SAMLRequest": base64.b64encode(deflated).decode("ascii"), "RelayState": relay_state}
    )
    return f"{sso_url}{'&' if urlsplit(sso_url).query else '?'}{query}"


def sp_metadata(*, entity_id: str, acs_url: str) -> bytes:
    """TLO's service provider metadata for one tenant (SAML Metadata §2.4.4)."""
    return (
        f'<md:EntityDescriptor xmlns:md="{MD}" entityID={quoteattr(entity_id)}>'
        f'<md:SPSSODescriptor AuthnRequestsSigned="false" WantAssertionsSigned="true" '
        f'protocolSupportEnumeration="{_PROTOCOL}">'
        f"<md:NameIDFormat>{NAMEID_PERSISTENT}</md:NameIDFormat>"
        f'<md:AssertionConsumerService Binding="{_POST}" Location={quoteattr(acs_url)} '
        f'index="0" isDefault="true"/>'
        f"</md:SPSSODescriptor></md:EntityDescriptor>"
    ).encode()


def _check_certificate(der: bytes) -> x509.Certificate:
    """A signing certificate TLO accepts: RSA of 2,048 bits or more, or EC P-256/384/521."""
    try:
        certificate = x509.load_der_x509_certificate(der)
    except ValueError:
        raise MetadataError("certificate", "a signing certificate cannot be read") from None
    key = certificate.public_key()
    if isinstance(key, rsa.RSAPublicKey):
        if key.key_size < 2048:
            raise MetadataError("certificate", "an RSA signing key must have at least 2048 bits")
    elif not (isinstance(key, ec.EllipticCurvePublicKey) and isinstance(key.curve, _CURVES)):
        raise MetadataError("certificate", "a signing key must be RSA or EC P-256/384/521")
    return certificate


def _https(url: str | None, *, allow_http: bool) -> str:
    schemes = ("https", "http") if allow_http else ("https",)
    if not url or urlsplit(url).scheme not in schemes or not urlsplit(url).hostname:
        raise MetadataError("sso_url", "the provider's sign-in address must start with https://")
    if not url.isprintable() or len(url) > 2048:
        raise MetadataError("sso_url", "the provider's sign-in address is not usable")
    return url


def parse_idp_metadata(data: bytes, *, allow_http: bool = False) -> IdpMetadata:
    """The entity ID, sign-in URL and signing certificates of a provider's metadata.

    Args:
        data: One ``EntityDescriptor`` (UTF-8 XML, at most 1 MiB).
        allow_http: Accept an ``http://`` sign-in URL (development only).

    Raises:
        MetadataError: For aggregates, a provider without SAML 2.0 or the redirect binding, or
            one without a usable signing certificate.
    """
    try:
        root = parse(data, MAX_METADATA)
    except UnsafeXmlError as error:
        raise MetadataError("metadata", f"the metadata cannot be read: {error}") from None
    if root.tag == f"{{{MD}}}EntitiesDescriptor":
        raise MetadataError("metadata", "give the metadata of one provider, not a federation")
    if root.tag != f"{{{MD}}}EntityDescriptor":
        raise MetadataError("metadata", "this is not SAML metadata (no EntityDescriptor)")
    entity_id = root.get("entityID") or ""
    if not 0 < len(entity_id) <= 1024 or not entity_id.isprintable():
        raise MetadataError("metadata", "the metadata has no usable entityID")
    idps = [
        d
        for d in root.findall("md:IDPSSODescriptor", NS)
        if _PROTOCOL in (d.get("protocolSupportEnumeration") or "").split()
    ]
    if len(idps) != 1:
        raise MetadataError("metadata", "the metadata must describe one SAML 2.0 provider")
    idp = idps[0]
    # WantAuthnRequestsSigned is not refused: providers such as Keycloak publish "true" in
    # their realm metadata whatever each client needs. TLO sends unsigned requests (ADR-0055);
    # a provider that insists refuses the sign-in at its end, which the set-up guide covers.
    redirects = [
        s.get("Location")
        for s in idp.findall("md:SingleSignOnService", NS)
        if s.get("Binding") == _REDIRECT
    ]
    if not redirects:
        raise MetadataError("sso_url", "the provider offers no HTTP-Redirect sign-in address")
    sso_url = _https(redirects[0], allow_http=allow_http)
    certificates: list[bytes] = []
    for descriptor in idp.findall("md:KeyDescriptor", NS):
        if descriptor.get("use") not in (None, "signing"):
            continue
        for text in descriptor.findall("ds:KeyInfo/ds:X509Data/ds:X509Certificate", NS):
            try:
                der = base64.b64decode("".join((text.text or "").split()), validate=True)
            except ValueError:
                raise MetadataError("certificate", "a signing certificate is not base64") from None
            _check_certificate(der)
            if der not in certificates:
                certificates.append(der)
    if not certificates:
        raise MetadataError("certificate", "the metadata holds no signing certificate")
    if len(certificates) > MAX_CERTIFICATES:
        raise MetadataError("certificate", f"more than {MAX_CERTIFICATES} signing certificates")
    return IdpMetadata(entity_id, sso_url, tuple(certificates))


def _time(value: str | None, what: str) -> datetime:
    """An ``xs:dateTime`` with a time zone (SAML Core §1.3.3 requires UTC)."""
    try:
        moment = datetime.fromisoformat(value or "")
    except ValueError:
        raise SamlError("bad_time", f"{what} is not a time") from None
    if moment.tzinfo is None:
        raise SamlError("bad_time", f"{what} has no time zone")
    return moment


def _text(element: etree._Element | None) -> str | None:
    """The text of an element that has no child elements; ``None`` otherwise."""
    if element is None or len(element):
        return None
    return (element.text or "").strip()


def _ids(root: etree._Element) -> list[str]:
    return [
        value
        for element in root.iter()
        for name in ("ID", "Id", "id")
        if (value := element.get(name)) is not None
    ]


def _signed_assertion(root: etree._Element, certificates: tuple[bytes, ...]) -> etree._Element:
    """The assertion as signed by one of ``certificates``: the only element used afterwards."""
    if root.tag != f"{{{SAMLP}}}Response":
        raise SamlError("not_a_response")
    if root.find(".//saml:EncryptedAssertion", NS) is not None:
        raise SamlError("encrypted")  # out of scope (ADR-0055)
    assertions = root.findall(".//saml:Assertion", NS)
    if len(assertions) != 1 or assertions[0].getparent() is not root:
        raise SamlError("assertion_count")
    expected_id = assertions[0].get("ID") or ""
    ids = _ids(root)
    if not expected_id or len(ids) != len(set(ids)):
        raise SamlError("duplicate_id")
    for der in certificates:
        # Checked again here, not only when stored: a weak key never verifies anything.
        certificate = _check_certificate(der)
        # A pinned key, not a chain: its dates are not checked (ADR-0055), so the check runs
        # at a moment the certificate is valid. Trust comes from the stored copy alone.
        config = SignatureConfiguration(
            location=f"./{{{SAML}}}Assertion/",
            expect_references=1,
            signature_methods=_METHODS,
            digest_algorithms=_DIGESTS,
            verification_time=certificate.not_valid_before_utc,
        )
        try:
            result = XMLVerifier().verify(
                root, x509_cert=certificate, expect_config=config, id_attribute="ID"
            )
        except (InvalidSignature, InvalidInput, SignXMLException, etree.DocumentInvalid):
            continue
        except (ValueError, TypeError, KeyError, NotImplementedError) as error:
            # signxml lets these through for unknown algorithm URIs, a bad SignatureValue or an
            # unknown curve: a refusal like any other, never a 500 (T35).
            _LOG.info("signature unreadable", extra={"error_type": type(error).__name__})
            continue
        if isinstance(result, list):  # pragma: no cover - expect_references=1 returns one
            raise SamlError("references")
        signed = result.signed_xml
        if signed is None or not _signed_as_expected(signed, result.signature_xml, expected_id):
            raise SamlError("signed_part")
        return signed
    raise SamlError("signature")


def _signed_as_expected(
    signed: etree._Element, signature: etree._Element | None, expected_id: str
) -> bool:
    """The signature covers exactly the assertion, by its ID, with SAML's two transforms only."""
    if signature is None:
        return False
    references = signature.findall("ds:SignedInfo/ds:Reference", NS)
    if len(references) != 1 or references[0].get("URI") != f"#{expected_id}":
        return False
    transforms = {
        t.get("Algorithm") for t in references[0].findall("ds:Transforms/ds:Transform", NS)
    }
    return (
        signed.tag == f"{{{SAML}}}Assertion"
        and signed.get("ID") == expected_id
        and transforms <= _TRANSFORMS
    )


def _check_hash(value: str | None, expected_hash: str) -> bool:
    digest = hashlib.sha256((value or "").encode()).hexdigest()
    return value is not None and hmac.compare_digest(digest, expected_hash)


def verify_response(
    data: bytes,
    *,
    idp: IdpMetadata,
    sp_entity_id: str,
    acs_url: str,
    request_id_hash: str,
    now: datetime,
) -> Assertion:
    """The checked assertion of a provider's answer (every check of ADR-0055).

    Args:
        data: The decoded ``SAMLResponse`` (UTF-8 XML).
        idp: The tenant's provider (entity ID and pinned certificates).
        sp_entity_id: TLO's entity ID for the tenant (the audience).
        acs_url: TLO's assertion consumer address for the tenant (the recipient).
        request_id_hash: SHA-256 (hex) of the AuthnRequest ID this answer must be for.
        now: The current time.

    Returns:
        The assertion's ID, NameID, attributes and validity, read from signed data only.

    Raises:
        SamlDeniedError: If the provider answered with another status than success.
        SamlError: If any other check fails.
    """
    try:
        root = parse(data)
    except UnsafeXmlError:
        raise SamlError("xml") from None
    status = root.find("samlp:Status/samlp:StatusCode", NS)
    if root.tag == f"{{{SAMLP}}}Response" and (status is None or status.get("Value") != _SUCCESS):
        raise SamlDeniedError("status")
    # The unsigned envelope must agree too, where it says something (SAML Profiles §4.1.4.3).
    destination, in_response_to = root.get("Destination"), root.get("InResponseTo")
    if destination is not None and destination != acs_url:
        raise SamlError("destination")
    if in_response_to is not None and not _check_hash(in_response_to, request_id_hash):
        raise SamlError("in_response_to")
    outer_issuer = root.find("saml:Issuer", NS)
    if outer_issuer is not None and _text(outer_issuer) != idp.entity_id:
        raise SamlError("issuer")
    assertion = _signed_assertion(root, idp.certificates)
    # From here on only ``assertion`` (signed data) is read.
    return _check_assertion(
        assertion,
        idp=idp,
        sp_entity_id=sp_entity_id,
        acs_url=acs_url,
        request_id_hash=request_id_hash,
        now=now,
    )


def _check_assertion(
    assertion: etree._Element,
    *,
    idp: IdpMetadata,
    sp_entity_id: str,
    acs_url: str,
    request_id_hash: str,
    now: datetime,
) -> Assertion:
    if _text(assertion.find("saml:Issuer", NS)) != idp.entity_id:
        raise SamlError("issuer")
    issued = _time(assertion.get("IssueInstant"), "IssueInstant")
    if issued > now + LEEWAY:
        raise SamlError("issued_in_future")
    if issued < now - MAX_ASSERTION_AGE:
        raise SamlError("too_old")
    conditions = assertion.find("saml:Conditions", NS)
    if conditions is None:
        raise SamlError("no_conditions")
    until = [now + MAX_ASSERTION_AGE]
    if (before := conditions.get("NotBefore")) is not None and _time(
        before, "NotBefore"
    ) > now + LEEWAY:
        raise SamlError("not_yet_valid")
    if (after := conditions.get("NotOnOrAfter")) is not None:
        ends = _time(after, "NotOnOrAfter")
        if ends <= now - LEEWAY:
            raise SamlError("expired")
        until.append(ends)
    restrictions = conditions.findall("saml:AudienceRestriction", NS)
    if not restrictions or any(
        sp_entity_id not in [_text(a) for a in r.findall("saml:Audience", NS)] for r in restrictions
    ):
        raise SamlError("audience")
    subject = assertion.find("saml:Subject", NS)
    name = None if subject is None else subject.find("saml:NameID", NS)
    if name is None or name.get("Format") != NAMEID_PERSISTENT:
        raise SamlError("name_id_format")
    name_id = _text(name)
    if (
        not name_id
        or len(name_id) > MAX_NAME_ID
        or not name_id.isprintable()
        or (name.get("NameQualifier") not in (None, idp.entity_id))
        or (name.get("SPNameQualifier") not in (None, sp_entity_id))
    ):
        raise SamlError("name_id")
    confirmed = False
    for confirmation in (
        subject.findall("saml:SubjectConfirmation", NS) if subject is not None else []
    ):
        data = confirmation.find("saml:SubjectConfirmationData", NS)
        if confirmation.get("Method") != _BEARER or data is None:
            continue
        ends_at = data.get("NotOnOrAfter")
        if (
            data.get("Recipient") == acs_url
            and ends_at is not None
            and _time(ends_at, "NotOnOrAfter") > now - LEEWAY
            and data.get("NotBefore") is None
            and _check_hash(data.get("InResponseTo"), request_id_hash)
        ):
            confirmed = True
            until.append(_time(ends_at, "NotOnOrAfter"))
    if not confirmed:
        raise SamlError("subject_confirmation")
    attributes: dict[str, list[str]] = {}
    for attribute in assertion.findall("saml:AttributeStatement/saml:Attribute", NS):
        values = [
            v
            for v in (_text(e) for e in attribute.findall("saml:AttributeValue", NS))
            if v is not None
        ]
        attributes.setdefault(attribute.get("Name") or "", []).extend(values)
    return Assertion(assertion.get("ID") or "", name_id, attributes, max(until) + LEEWAY)
