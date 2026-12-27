"""A test SAML identity provider: keys, certificates and signed answers built at run time.

Plan step P2.24 (IN-10). Nothing secret is committed: every key is generated when the tests run.
"""

from __future__ import annotations

import base64
import copy
import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import cache

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.x509.oid import NameOID
from lxml import etree
from signxml.algorithms import CanonicalizationMethod, DigestAlgorithm, SignatureMethod
from signxml.signer import XMLSigner
from tlo_api.auth.saml import NAMEID_PERSISTENT, SAML, SAMLP, IdpMetadata

IDP = "https://idp.example.test/realms/acme"
SSO_URL = "https://idp.example.test/realms/acme/protocol/saml"
SP = "https://tlo.example.test/v1/auth/saml/metadata/acme"
ACS = "https://tlo.example.test/v1/auth/saml/acs/acme"
REQUEST_ID = "_" + "ab" * 32
REQUEST_HASH = hashlib.sha256(REQUEST_ID.encode()).hexdigest()
NOW = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)

PrivateKey = rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey


@dataclass(frozen=True)
class Signer:
    """A signing key and its self-signed certificate."""

    key: PrivateKey
    certificate: x509.Certificate

    @property
    def der(self) -> bytes:
        """The certificate, DER."""
        return self.certificate.public_bytes(serialization.Encoding.DER)


def _certificate(key: PrivateKey, *, sha1: bool = False) -> x509.Certificate:
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test idp")])
    start = datetime(2020, 1, 1, tzinfo=UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(start)
        # Expired long ago on purpose: certificate dates are not checked (ADR-0055).
        .not_valid_after(start + timedelta(days=30))
    )
    return builder.sign(key, hashes.SHA1() if sha1 else hashes.SHA256())  # noqa: S303


@cache
def rsa_signer(bits: int = 2048, seed: int = 0) -> Signer:
    """An RSA key (``seed`` only tells apart keys of the same size) with its certificate."""
    del seed
    key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    return Signer(key, _certificate(key))


@cache
def ec_signer(curve: str = "secp256r1") -> Signer:
    """An EC key with its certificate."""
    key = ec.generate_private_key(
        {"secp256r1": ec.SECP256R1(), "secp256k1": ec.SECP256K1(), "secp384r1": ec.SECP384R1()}[
            curve
        ]
    )
    return Signer(key, _certificate(key))


def idp_metadata(*signers: Signer) -> IdpMetadata:
    """The stored provider of the tests, trusting ``signers`` (default: the main RSA key)."""
    return IdpMetadata(IDP, SSO_URL, tuple(s.der for s in (signers or (rsa_signer(),))))


def instant(moment: datetime) -> str:
    """An ``xs:dateTime`` in UTC."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Answer:
    """The pieces of a provider answer; tests change one and build the XML."""

    assertion_id: str = "_assertion1"
    issuer: str = IDP
    issue_instant: datetime = NOW - timedelta(seconds=5)
    name_id: str = "person-0001"
    name_id_format: str = NAMEID_PERSISTENT
    audience: str = SP
    recipient: str = ACS
    in_response_to: str = REQUEST_ID
    not_before: datetime | None = NOW - timedelta(seconds=5)
    not_on_or_after: datetime | None = NOW + timedelta(minutes=5)
    confirmation_until: datetime = NOW + timedelta(minutes=5)
    status: str = "urn:oasis:names:tc:SAML:2.0:status:Success"
    destination: str = ACS
    attributes: dict[str, list[str]] = field(default_factory=lambda: {"tlo-roles": ["planner"]})

    def assertion(self) -> etree._Element:
        """The unsigned assertion."""
        conditions = "".join(
            f' {name}="{instant(value)}"'
            for name, value in (
                ("NotBefore", self.not_before),
                ("NotOnOrAfter", self.not_on_or_after),
            )
            if value is not None
        )
        attributes = "".join(
            f'<saml:Attribute Name="{name}">'
            + "".join(f"<saml:AttributeValue>{v}</saml:AttributeValue>" for v in values)
            + "</saml:Attribute>"
            for name, values in self.attributes.items()
        )
        xml = (
            f'<saml:Assertion xmlns:saml="{SAML}" ID="{self.assertion_id}" Version="2.0" '
            f'IssueInstant="{instant(self.issue_instant)}">'
            f"<saml:Issuer>{self.issuer}</saml:Issuer>"
            f"<saml:Subject>"
            f'<saml:NameID Format="{self.name_id_format}">{self.name_id}</saml:NameID>'
            f'<saml:SubjectConfirmation Method="urn:oasis:names:tc:SAML:2.0:cm:bearer">'
            f'<saml:SubjectConfirmationData InResponseTo="{self.in_response_to}" '
            f'Recipient="{self.recipient}" NotOnOrAfter="{instant(self.confirmation_until)}"/>'
            f"</saml:SubjectConfirmation></saml:Subject>"
            f"<saml:Conditions{conditions}><saml:AudienceRestriction>"
            f"<saml:Audience>{self.audience}</saml:Audience>"
            f"</saml:AudienceRestriction></saml:Conditions>"
            f"<saml:AttributeStatement>{attributes}</saml:AttributeStatement>"
            f"</saml:Assertion>"
        )
        return etree.fromstring(xml.encode())

    def response(
        self,
        *,
        signer: Signer | None = None,
        sign: bool = True,
        signature_method: SignatureMethod = SignatureMethod.RSA_SHA256,
        digest: DigestAlgorithm = DigestAlgorithm.SHA256,
    ) -> etree._Element:
        """The response, its assertion signed by ``signer`` (the main RSA key by default)."""
        assertion = self.assertion()
        if sign:
            assertion = sign_assertion(
                assertion, signer or rsa_signer(), signature_method=signature_method, digest=digest
            )
        root = etree.fromstring(
            (
                f'<samlp:Response xmlns:samlp="{SAMLP}" xmlns:saml="{SAML}" ID="_response1" '
                f'Version="2.0" IssueInstant="{instant(self.issue_instant)}" '
                f'Destination="{self.destination}" InResponseTo="{self.in_response_to}">'
                f"<saml:Issuer>{self.issuer}</saml:Issuer>"
                f'<samlp:Status><samlp:StatusCode Value="{self.status}"/></samlp:Status>'
                f"</samlp:Response>"
            ).encode()
        )
        root.append(assertion)
        return root

    def xml(self, **options: object) -> bytes:
        """The response as bytes."""
        return etree.tostring(self.response(**options))  # type: ignore[arg-type]


def sign_assertion(
    assertion: etree._Element,
    signer: Signer,
    *,
    signature_method: SignatureMethod = SignatureMethod.RSA_SHA256,
    digest: DigestAlgorithm = DigestAlgorithm.SHA256,
) -> etree._Element:
    """``assertion`` with an enveloped signature over its ID, as identity providers make it."""
    xml_signer = XMLSigner(
        signature_algorithm=signature_method,
        digest_algorithm=digest,
        c14n_algorithm=CanonicalizationMethod.EXCLUSIVE_XML_CANONICALIZATION_1_0,
    )
    signed = xml_signer.sign(
        assertion,
        key=signer.key,
        cert=[signer.certificate],
        reference_uri="#" + assertion.get("ID", ""),
        id_attribute="ID",
    )
    return signed


def deep_copy(element: etree._Element) -> etree._Element:
    """A detached copy of ``element``."""
    return copy.deepcopy(element)


def b64(data: bytes) -> str:
    """Base64 text, as a provider posts the answer."""
    return base64.b64encode(data).decode("ascii")


def metadata_xml(
    signers: tuple[Signer, ...] = (),
    *,
    entity_id: str = IDP,
    sso_url: str = SSO_URL,
    want_signed: bool = False,
    binding: str = "HTTP-Redirect",
) -> bytes:
    """A provider's metadata (as Keycloak publishes it, reduced)."""
    keys = "".join(
        '<md:KeyDescriptor use="signing"><ds:KeyInfo><ds:X509Data><ds:X509Certificate>'
        f"{b64(s.der)}</ds:X509Certificate></ds:X509Data></ds:KeyInfo></md:KeyDescriptor>"
        for s in (signers or (rsa_signer(),))
    )
    return (
        f'<md:EntityDescriptor xmlns:md="urn:oasis:names:tc:SAML:2.0:metadata" '
        f'xmlns:ds="http://www.w3.org/2000/09/xmldsig#" entityID="{entity_id}">'
        f'<md:IDPSSODescriptor WantAuthnRequestsSigned="{str(want_signed).lower()}" '
        f'protocolSupportEnumeration="urn:oasis:names:tc:SAML:2.0:protocol">{keys}'
        f"<md:NameIDFormat>{NAMEID_PERSISTENT}</md:NameIDFormat>"
        f'<md:SingleSignOnService Binding="urn:oasis:names:tc:SAML:2.0:bindings:{binding}" '
        f'Location="{sso_url}"/>'
        f"</md:IDPSSODescriptor></md:EntityDescriptor>"
    ).encode()


def sha1_signed(answer: Answer, signer: Signer) -> bytes:
    """``answer`` signed with RSA-SHA1 and a SHA-1 digest, built by hand.

    signxml refuses to sign with SHA-1, which is why this exists: it lets the tests show that
    such a signature, though correct, is refused.
    """
    assert isinstance(signer.key, rsa.RSAPrivateKey)
    root = answer.response(sign=False)
    assertion = root.find(f"{{{SAML}}}Assertion")
    assert assertion is not None
    ds = "http://www.w3.org/2000/09/xmldsig#"
    digest = hashlib.sha1(  # noqa: S324 - the weak hash is the point of the test
        etree.tostring(assertion, method="c14n", exclusive=True)
    ).digest()
    signature = etree.fromstring(
        (
            f'<ds:Signature xmlns:ds="{ds}"><ds:SignedInfo>'
            '<ds:CanonicalizationMethod Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#"/>'
            f'<ds:SignatureMethod Algorithm="{ds}rsa-sha1"/>'
            f'<ds:Reference URI="#{answer.assertion_id}"><ds:Transforms>'
            f'<ds:Transform Algorithm="{ds}enveloped-signature"/>'
            '<ds:Transform Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#"/>'
            f'</ds:Transforms><ds:DigestMethod Algorithm="{ds}sha1"/>'
            f"<ds:DigestValue>{b64(digest)}</ds:DigestValue></ds:Reference></ds:SignedInfo>"
            "<ds:SignatureValue/></ds:Signature>"
        ).encode()
    )
    assertion.append(signature)
    signed_info = signature[0]
    value = signer.key.sign(
        etree.tostring(signed_info, method="c14n", exclusive=True),
        padding.PKCS1v15(),
        hashes.SHA1(),  # noqa: S303
    )
    signature[1].text = b64(value)
    return etree.tostring(root)
