"""The SAML protocol checks: requests, metadata, signatures and every assertion rule (P2.24).

ADR-0055. Answers are signed at run time with keys made for the test (tests/saml_support.py).
The signature wrapping cases follow Somorovsky et al., "On Breaking SAML: Be Whoever You Want
to Be" (USENIX Security 2012), and the comment trick of CVE-2017-11427.
"""

from __future__ import annotations

import base64
import zlib
from collections.abc import Callable
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from lxml import etree
from saml_support import (
    ACS,
    DS,
    EXC_C14N,
    IDP,
    INCL_C14N,
    NOW,
    REQUEST_HASH,
    REQUEST_ID,
    SP,
    SSO_URL,
    Answer,
    deep_copy,
    ec_signer,
    hand_signed,
    idp_metadata,
    metadata_xml,
    rsa_signer,
    sha1_signed,
)
from signxml.algorithms import DigestAlgorithm, SignatureMethod
from tlo_api.auth.safe_xml import parse
from tlo_api.auth.saml import (
    NS,
    SAML,
    Assertion,
    IdpMetadata,
    MetadataError,
    SamlDeniedError,
    SamlError,
    authn_request,
    parse_idp_metadata,
    redirect_url,
    saml_key,
    sp_metadata,
    verify_response,
)


def _verify(xml: bytes, idp: IdpMetadata | None = None) -> Assertion:
    return verify_response(
        xml,
        idp=idp or idp_metadata(),
        sp_entity_id=SP,
        acs_url=ACS,
        request_id_hash=REQUEST_HASH,
        now=NOW,
    )


def _refused(xml: bytes, code: str, idp: IdpMetadata | None = None) -> None:
    with pytest.raises(SamlError) as caught:
        _verify(xml, idp)
    assert caught.value.code == code


@pytest.mark.req("IN-10")
def test_a_signed_answer_passes_and_gives_signed_values_only() -> None:
    assertion = _verify(Answer().xml())
    assert assertion.assertion_id == "_assertion1"
    assert assertion.name_id == "person-0001"
    assert assertion.attributes == {"tlo-roles": ["planner"]}
    assert assertion.valid_until >= NOW + timedelta(minutes=5)


@pytest.mark.req("IN-10")
@pytest.mark.parametrize(
    ("method", "digest"),
    [
        (SignatureMethod.RSA_SHA384, DigestAlgorithm.SHA384),
        (SignatureMethod.RSA_SHA512, DigestAlgorithm.SHA512),
    ],
)
def test_sha2_variants_pass(method: SignatureMethod, digest: DigestAlgorithm) -> None:
    _verify(Answer().xml(signature_method=method, digest=digest))


@pytest.mark.req("IN-10")
def test_an_ec_key_and_a_rotated_key_pass() -> None:
    ec = ec_signer()
    xml = Answer().xml(signer=ec, signature_method=SignatureMethod.ECDSA_SHA256)
    _verify(xml, idp_metadata(rsa_signer(), ec))
    # Key rotation: the provider publishes the old and the new certificate.
    new = rsa_signer(seed=1)
    _verify(Answer().xml(signer=new), idp_metadata(rsa_signer(), new))


@pytest.mark.req("IN-10")
def test_sha1_is_refused() -> None:
    _refused(sha1_signed(Answer(), rsa_signer()), "signature")


@pytest.mark.req("IN-10")
def test_a_correct_hand_made_signature_passes() -> None:
    # The baseline of the cases below: the helper itself makes valid signatures.
    assert _verify(hand_signed(Answer(), rsa_signer())).name_id == "person-0001"


@pytest.mark.req("IN-10")
@pytest.mark.parametrize(
    ("options", "code"),
    [
        # The whole document is signed, not the assertion by its ID (the reference must be
        # "#<assertion ID>"): what is read must be what is signed.
        ({"uri": ""}, "signed_part"),
        # The signature in the assertion covers the response, not the assertion.
        ({"uri": "#_response1"}, "signed_part"),
        # A transform outside SAML's two (here inclusive c14n): refused.
        ({"transforms": (f"{DS}enveloped-signature", INCL_C14N)}, "signed_part"),
        ({"transforms": (EXC_C14N,)}, "signature"),  # no enveloped transform: digest differs
    ],
)
def test_a_signature_over_anything_but_the_assertion_is_refused(
    options: dict[str, object], code: str
) -> None:
    _refused(hand_signed(Answer(), rsa_signer(), **options), code)  # type: ignore[arg-type]


@pytest.mark.req("IN-10")
def test_a_signed_response_with_an_unsigned_assertion_is_refused() -> None:
    from signxml.algorithms import CanonicalizationMethod
    from signxml.signer import XMLSigner

    root = Answer().response(sign=False)
    signed = XMLSigner(
        c14n_algorithm=CanonicalizationMethod.EXCLUSIVE_XML_CANONICALIZATION_1_0
    ).sign(
        root,
        key=rsa_signer().key,
        cert=[rsa_signer().certificate],
        reference_uri="#_response1",
        id_attribute="ID",
    )
    _refused(etree.tostring(signed), "signature")


@pytest.mark.req("IN-10")
@pytest.mark.parametrize(
    "options",
    [
        {"method": "http://example.test/unknown-signature-method"},
        {"value": ""},
        {"value": "not base64 !"},
        {"transforms": (f"{DS}enveloped-signature", "http://example.test/unknown-c14n")},
    ],
)
def test_broken_signatures_are_refused_never_an_error(options: dict[str, object]) -> None:
    _refused(hand_signed(Answer(), rsa_signer(), **options), "signature")  # type: ignore[arg-type]


@pytest.mark.req("IN-10")
def test_only_the_stored_certificate_counts_not_keyinfo() -> None:
    attacker = rsa_signer(seed=2)
    # Signed by the attacker, with the attacker's certificate in KeyInfo.
    _refused(Answer().xml(signer=attacker), "signature")


@pytest.mark.req("IN-10")
def test_weak_stored_keys_never_verify() -> None:
    for weak in (rsa_signer(bits=1024), ec_signer("secp256k1")):
        with pytest.raises(MetadataError):
            _verify(Answer().xml(), idp_metadata(weak))


@pytest.mark.req("IN-10")
def test_unsigned_and_tampered_answers_are_refused() -> None:
    _refused(Answer().xml(sign=False), "signature")
    tampered = Answer().xml().replace(b"person-0001", b"person-0002")
    _refused(tampered, "signature")
    more_roles = Answer().xml().replace(b">planner<", b">admin<")
    _refused(more_roles, "signature")


@pytest.mark.req("IN-10")
def test_comment_inside_the_name_id_is_refused() -> None:
    # CVE-2017-11427: a comment does not change the canonical form but cuts the text.
    xml = Answer(name_id="admin@example.test.evil").xml()
    _refused(xml.replace(b"admin@example.test.evil", b"admin@example.test<!---->.evil"), "xml")


def _wrap(mutate: Callable[[etree._Element, etree._Element, etree._Element], None]) -> bytes:
    """A signature wrapping attack: ``mutate(response, signed, evil)`` places the pieces."""
    root = Answer().response()
    signed = root.find("saml:Assertion", NS)
    assert signed is not None
    evil = deep_copy(signed)
    name = evil.find("saml:Subject/saml:NameID", NS)
    assert name is not None
    name.text = "admin"
    signature = evil.find("{http://www.w3.org/2000/09/xmldsig#}Signature")
    assert signature is not None
    evil.remove(signature)
    mutate(root, signed, evil)
    return etree.tostring(root)


def _evil_first(root: etree._Element, signed: etree._Element, evil: etree._Element) -> None:
    root.remove(signed)
    root.append(evil)
    extensions = etree.SubElement(root, "{urn:oasis:names:tc:SAML:2.0:protocol}Extensions")
    extensions.append(signed)


def _evil_new_id(root: etree._Element, signed: etree._Element, evil: etree._Element) -> None:
    evil.set("ID", "_evil")
    root.insert(2, evil)


def _evil_same_id(root: etree._Element, signed: etree._Element, evil: etree._Element) -> None:
    root.insert(2, evil)


def _signed_in_evil(root: etree._Element, signed: etree._Element, evil: etree._Element) -> None:
    root.remove(signed)
    evil.set("ID", "_evil")
    evil.append(signed)
    root.append(evil)


def _signed_in_signature(
    root: etree._Element, signed: etree._Element, evil: etree._Element
) -> None:
    signature = signed.find("{http://www.w3.org/2000/09/xmldsig#}Signature")
    assert signature is not None
    root.remove(signed)
    evil.set("ID", "_evil")
    holder = etree.SubElement(signature, "{http://www.w3.org/2000/09/xmldsig#}Object")
    holder.append(deep_copy(signed))
    evil.append(signature)
    root.append(evil)


@pytest.mark.req("IN-10")
@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (_evil_first, "assertion_count"),
        (_evil_new_id, "assertion_count"),
        (_evil_same_id, "assertion_count"),
        (_signed_in_evil, "assertion_count"),
        (_signed_in_signature, "assertion_count"),
    ],
)
def test_signature_wrapping_is_refused(
    mutate: Callable[[etree._Element, etree._Element, etree._Element], None], code: str
) -> None:
    _refused(_wrap(mutate), code)


@pytest.mark.req("IN-10")
def test_duplicate_ids_anywhere_are_refused() -> None:
    root = Answer().response()
    root.set("ID", "_assertion1")
    _refused(etree.tostring(root), "duplicate_id")


@pytest.mark.req("IN-10")
def test_encrypted_assertions_and_other_roots_are_refused() -> None:
    root = Answer().response()
    etree.SubElement(root, f"{{{SAML}}}EncryptedAssertion")
    _refused(etree.tostring(root), "encrypted")
    signed = Answer().response().find("saml:Assertion", NS)
    assert signed is not None
    _refused(etree.tostring(signed), "not_a_response")


@pytest.mark.req("IN-10")
def test_a_failure_status_is_a_denial() -> None:
    with pytest.raises(SamlDeniedError):
        _verify(Answer(status="urn:oasis:names:tc:SAML:2.0:status:Responder").xml())


@pytest.mark.req("IN-10")
@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (Answer(issuer="https://other.example.test"), "issuer"),
        (Answer(audience="https://tlo.example.test/v1/auth/saml/metadata/other"), "audience"),
        (Answer(recipient=ACS + "x"), "subject_confirmation"),
        (Answer(in_response_to="_" + "cd" * 32), "in_response_to"),
        (Answer(issue_instant=NOW + timedelta(minutes=2)), "issued_in_future"),
        (Answer(issue_instant=NOW - timedelta(minutes=11)), "too_old"),
        (Answer(not_before=NOW + timedelta(minutes=2)), "not_yet_valid"),
        (Answer(not_on_or_after=NOW - timedelta(minutes=2)), "expired"),
        (Answer(confirmation_until=NOW - timedelta(minutes=2)), "subject_confirmation"),
        (
            Answer(name_id_format="urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress"),
            "name_id_format",
        ),
        (
            Answer(name_id_format="urn:oasis:names:tc:SAML:2.0:nameid-format:transient"),
            "name_id_format",
        ),
        (Answer(name_id="x" * 257), "name_id"),
    ],
)
def test_assertion_checks_refuse(answer: Answer, code: str) -> None:
    _refused(answer.xml(), code)


@pytest.mark.req("IN-10")
def test_clock_leeway_of_one_minute_is_tolerated() -> None:
    _verify(Answer(issue_instant=NOW + timedelta(seconds=50)).xml())
    _verify(Answer(not_before=NOW + timedelta(seconds=50)).xml())
    _verify(Answer(not_on_or_after=NOW - timedelta(seconds=50)).xml())


@pytest.mark.req("IN-10")
def test_the_signed_in_response_to_is_checked_even_without_the_outer_one() -> None:
    root = Answer(in_response_to="_" + "cd" * 32).response()
    del root.attrib["InResponseTo"]
    _refused(etree.tostring(root), "subject_confirmation")


@pytest.mark.req("IN-10")
def test_the_outer_envelope_must_agree_when_present() -> None:
    root = Answer().response()
    root.set("Destination", "https://elsewhere.example.test/acs")
    _refused(etree.tostring(root), "destination")
    root = Answer().response()
    issuer = root.find("saml:Issuer", NS)
    assert issuer is not None
    issuer.text = "https://other.example.test"
    _refused(etree.tostring(root), "issuer")


@pytest.mark.req("IN-10")
def test_values_with_child_elements_are_ignored() -> None:
    answer = Answer(attributes={"tlo-roles": ["planner", "<x>admin</x>"]})
    assert _verify(answer.xml()).attributes == {"tlo-roles": ["planner"]}


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.data())
@pytest.mark.req("IN-10")
def test_any_single_byte_change_is_refused_or_harmless(data: st.DataObject) -> None:
    xml = Answer().xml()
    baseline = _verify(xml)
    at = data.draw(st.integers(0, len(xml) - 1))
    byte = data.draw(st.integers(0x20, 0x7E).filter(lambda b: b != xml[at]))
    changed = xml[:at] + bytes([byte]) + xml[at + 1 :]
    try:
        result = _verify(changed)
    except SamlError:
        return
    assert result == baseline


@pytest.mark.req("IN-10")
def test_authn_request_travels_deflated_in_the_redirect() -> None:
    request = authn_request(
        request_id=REQUEST_ID, sp_entity_id=SP, acs_url=ACS, destination=SSO_URL, now=NOW
    )
    url = redirect_url(SSO_URL + "?kc=1", request, "relay")
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert query["kc"] == ["1"]
    assert query["RelayState"] == ["relay"]
    inflated = zlib.decompress(base64.b64decode(query["SAMLRequest"][0]), -15)
    assert inflated == request
    root = parse(inflated)
    assert root.get("ID") == REQUEST_ID
    assert root.get("AssertionConsumerServiceURL") == ACS
    policy = root.find("{urn:oasis:names:tc:SAML:2.0:protocol}NameIDPolicy")
    assert policy is not None
    assert policy.get("Format", "").endswith(":persistent")


@pytest.mark.req("IN-10")
def test_sp_metadata_is_safe_xml_with_escaped_values() -> None:
    root = parse(sp_metadata(entity_id='https://tlo.test/x"&<', acs_url=ACS))
    assert root.get("entityID") == 'https://tlo.test/x"&<'
    descriptor = root.find("md:SPSSODescriptor", NS)
    assert descriptor is not None
    assert descriptor.get("WantAssertionsSigned") == "true"


@pytest.mark.req("IN-10")
def test_saml_keys_are_distinct_from_oidc_and_stable() -> None:
    assert saml_key(IDP, "a") == saml_key(IDP, "a")
    assert saml_key(IDP, "a") != saml_key(IDP, "b") != saml_key(IDP + "/", "a")
    assert len(saml_key(IDP, "a")) == 64


@pytest.mark.req("IN-10")
def test_metadata_gives_entity_sso_url_and_certificates() -> None:
    new = rsa_signer(seed=1)
    metadata = parse_idp_metadata(metadata_xml((rsa_signer(), new, rsa_signer())))
    assert metadata == IdpMetadata(IDP, SSO_URL, (rsa_signer().der, new.der))


@pytest.mark.req("IN-10")
def test_metadata_that_asks_for_signed_requests_is_accepted() -> None:
    # Keycloak says so in every realm's metadata (ADR-0055 implementation notes).
    assert parse_idp_metadata(metadata_xml(want_signed=True)).entity_id == IDP


@pytest.mark.req("IN-10")
@pytest.mark.parametrize(
    ("xml", "code"),
    [
        (metadata_xml(binding="HTTP-POST"), "sso_url"),
        (metadata_xml(sso_url="http://idp.example.test/sso"), "sso_url"),
        (metadata_xml(sso_url="javascript:alert(1)"), "sso_url"),
        (metadata_xml(entity_id=""), "metadata"),
        (metadata_xml((rsa_signer(bits=1024),)), "certificate"),
        (b"<EntitiesDescriptor xmlns='urn:oasis:names:tc:SAML:2.0:metadata'/>", "metadata"),
        (b"<x/>", "metadata"),
        (b"<!DOCTYPE x><x/>", "metadata"),
    ],
)
def test_metadata_is_refused(xml: bytes, code: str) -> None:
    with pytest.raises(MetadataError) as caught:
        parse_idp_metadata(xml)
    assert caught.value.code == code


@pytest.mark.req("IN-10")
def test_metadata_without_certificate_or_with_too_many_is_refused() -> None:
    plain = (
        metadata_xml().split(b"<md:KeyDescriptor")[0]
        + b"<md:NameIDFormat"
        + (metadata_xml().split(b"<md:NameIDFormat")[1])
    )
    with pytest.raises(MetadataError, match="no signing certificate"):
        parse_idp_metadata(plain)
    many = tuple(rsa_signer(seed=i) for i in range(11))
    with pytest.raises(MetadataError, match="more than 10"):
        parse_idp_metadata(metadata_xml(many))


@pytest.mark.req("IN-10")
def test_http_sign_in_address_only_when_allowed() -> None:
    url = "http://localhost:18080/realms/acme/protocol/saml"
    assert parse_idp_metadata(metadata_xml(sso_url=url), allow_http=True).sso_url == url
