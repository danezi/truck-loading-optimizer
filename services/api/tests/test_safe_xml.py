"""Tests for the safe XML parser used by SAML (plan step P2.24; IN-10; threat T34)."""

from __future__ import annotations

import time

import pytest
from tlo_api.auth.safe_xml import MAX_XML, UnsafeXmlError, parse


@pytest.mark.req("IN-10")
def test_plain_xml_is_parsed() -> None:
    root = parse(b'<?xml version="1.0" encoding="UTF-8"?><a x="1"><b>text</b></a>')
    assert root.tag == "a"
    assert root.findtext("b") == "text"


@pytest.mark.req("IN-10")
@pytest.mark.parametrize(
    "document",
    [
        # XXE: read a local file.
        b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>',
        # XXE over the network, and an external DTD.
        b'<!DOCTYPE a [<!ENTITY x SYSTEM "http://127.0.0.1:9/x">]><a>&x;</a>',
        b'<!DOCTYPE a SYSTEM "http://127.0.0.1:9/a.dtd"><a/>',
        # Parameter entities.
        b'<!DOCTYPE a [<!ENTITY % p SYSTEM "http://127.0.0.1:9/p">%p;]><a/>',
        # An empty DOCTYPE is refused too: SAML never needs one.
        b"<!DOCTYPE a><a/>",
    ],
)
def test_documents_with_a_doctype_are_refused(document: bytes) -> None:
    with pytest.raises(UnsafeXmlError, match=r"DOCTYPE|well-formed"):
        parse(document)


@pytest.mark.req("IN-10")
def test_billion_laughs_neither_expands_nor_passes() -> None:
    entities = "".join(f'<!ENTITY l{i} "{("&l" + str(i - 1) + ";") * 10}">' for i in range(1, 10))
    bomb = f'<!DOCTYPE a [<!ENTITY l0 "lol">{entities}]><a>&l9;</a>'.encode()
    started = time.monotonic()
    with pytest.raises(UnsafeXmlError):
        parse(bomb)
    assert time.monotonic() - started < 2


@pytest.mark.req("IN-10")
def test_size_comments_and_garbage() -> None:
    with pytest.raises(UnsafeXmlError, match="too large"):
        parse(b"<a>" + b"x" * MAX_XML + b"</a>")
    with pytest.raises(UnsafeXmlError, match="well-formed"):
        parse(b"<a><b></a>")
    # A comment inside a value is the known SAML name trick (CVE-2017-11427): refused.
    with pytest.raises(UnsafeXmlError, match="comments"):
        parse(b"<a><name>ad<!-- x -->min@example.com</name></a>")
    with pytest.raises(UnsafeXmlError, match="processing"):
        parse(b"<a><?pi x?></a>")
    for outside in (b"<!-- x --><a/>", b"<a/><!-- x -->", b"<?pi x?><a/>"):
        with pytest.raises(UnsafeXmlError, match="comments"):
            parse(outside)
    with pytest.raises(UnsafeXmlError, match="UTF-8"):
        parse('<?xml version="1.0" encoding="UTF-16"?><a/>'.encode("utf-16"))
    with pytest.raises(UnsafeXmlError, match="UTF-8"):
        parse('<?xml version="1.0" encoding="ISO-8859-1"?><a>\xe9</a>'.encode("latin-1"))
    assert parse(b"<a>" + b"x" * 1000 + b"</a>", max_bytes=2000).tag == "a"
