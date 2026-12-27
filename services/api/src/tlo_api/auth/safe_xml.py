"""Parse XML from outside without its dangers (P2.24; IN-10; threat T34).

SAML messages and identity provider metadata are XML that a browser or a tenant hands us.
XML parsers can be told by the document itself to read local files or URLs (external entities,
XXE), to expand a few bytes into gigabytes ("billion laughs"), or to fetch a DTD. So:

- the document is capped in size before it is parsed, and must be UTF-8;
- a document with a DOCTYPE is refused outright: SAML never needs one, and refusing it removes
  every entity trick at once;
- the parser resolves no entities, loads no DTD and touches no network;
- a comment or processing instruction anywhere refuses the document: a comment inside a name
  (``ad<!---->min``) is a known way to make two parsers read different names (CVE-2017-11427).

Example:
    >>> parse(b"<a><b>1</b></a>").findtext("b")
    '1'
"""

from __future__ import annotations

from typing import Final

from lxml import etree

__all__ = ["MAX_XML", "UnsafeXmlError", "parse"]

#: Largest XML document accepted by default (bytes): a SAML response is a few kilobytes.
MAX_XML: Final = 256 * 1024


class UnsafeXmlError(ValueError):
    """The document is too large, malformed, or uses a feature that is refused."""


def _parser() -> etree.XMLParser:
    # A fresh parser per document: lxml parsers keep state and are not thread-safe.
    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        remove_comments=False,
        remove_pis=False,
        huge_tree=False,
    )


def parse(data: bytes, max_bytes: int = MAX_XML) -> etree._Element:
    """The root element of ``data``, parsed safely.

    Args:
        data: The XML document, UTF-8 encoded.
        max_bytes: Largest document accepted (bytes).

    Returns:
        The root element.

    Raises:
        UnsafeXmlError: If the document is too large, not UTF-8, has a DOCTYPE, a comment or a
            processing instruction, or is not well-formed XML.
    """
    if len(data) > max_bytes:
        raise UnsafeXmlError("the XML document is too large")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise UnsafeXmlError("the XML document is not UTF-8") from None
    # Refused before libxml2 sees it: no DTD code runs at all, whatever its flags (defence in
    # depth; the parser below would neither load nor expand one).
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise UnsafeXmlError("an XML document with a DOCTYPE is refused")
    try:
        tree = etree.fromstring(data, parser=_parser())
    except etree.XMLSyntaxError:
        raise UnsafeXmlError("the XML document is not well-formed") from None
    docinfo = tree.getroottree().docinfo
    # lxml-stubs 0.5 lacks DocInfo.doctype, which lxml has had since 2.0.
    doctype: str = getattr(docinfo, "doctype", "")
    if doctype or docinfo.internalDTD is not None or docinfo.externalDTD is not None:
        raise UnsafeXmlError("an XML document with a DOCTYPE is refused")
    if docinfo.encoding.lower().replace("_", "-") not in ("utf-8", "utf8"):
        raise UnsafeXmlError("the XML document is not UTF-8")
    outside = [*tree.itersiblings(preceding=True), *tree.itersiblings()]
    if outside or any(True for _ in tree.iter(etree.Comment, etree.ProcessingInstruction)):
        raise UnsafeXmlError("an XML document with comments or processing instructions is refused")
    return tree
