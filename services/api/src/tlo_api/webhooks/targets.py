"""Which addresses a webhook may reach: SSRF protection (P2.20; IN-01; ADR-0053).

A webhook makes the API send requests to an address a tenant chose. Without care, that
address could be the API's own network: the database, a cloud metadata service
(``169.254.169.254``), an admin port on ``localhost``. So:

- the target must be ``https://`` (``http://`` only with ``TLO_WEBHOOK_ALLOW_HTTP``, refused in
  production), without user name, password or fragment, in printable ASCII (international
  names as ``xn--`` A-labels, other characters percent-encoded), at most 2,048 characters, on
  port 443 or a port from 1024 up (80 too for ``http://``);
- names like ``localhost``, names without a dot (which resolvers complete with their search
  domains, e.g. ``db``) and IP literals that are not public are refused when the subscription
  is saved, the short IPv4 forms (``127.1``) included;
- at each delivery the name is resolved **once**, within the attempt's deadline; if any of its
  addresses is not public, the delivery is refused. The connection then goes to that address
  (pinned), with the original name for TLS (SNI and certificate check) and the ``Host``
  header. A DNS answer that changes between the check and the connection (DNS rebinding)
  therefore cannot redirect it;
- redirects are never followed.

"Public" means :attr:`ipaddress.IPv4Address.is_global` (no private, loopback, link-local,
shared, reserved or documentation ranges), not multicast, not reserved and not site-local;
IPv6 addresses that embed an IPv4 address (mapped, translated, IPv4-compatible, 6to4,
Teredo, NAT64) are judged by that address too. The explicit checks keep the result the same
across Python patch releases, whose ``is_global`` tables changed (CVE-2024-4032).

Example:
    >>> is_public("93.184.215.14"), is_public("10.0.0.1"), is_public("::ffff:127.0.0.1")
    (True, False, False)
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Final
from urllib.parse import urlsplit

__all__ = [
    "MAX_URL",
    "AddressRefusedError",
    "Resolver",
    "Target",
    "TargetError",
    "canonical_url",
    "is_public",
    "literal_address",
    "parse_target",
    "pinned_address",
    "system_resolver",
]

#: Longest accepted target URL.
MAX_URL: Final = 2048

_NAT64: Final = ipaddress.IPv6Network("64:ff9b::/96")
#: IPv4-compatible (deprecated) and IPv4-translated (SIIT) prefixes: the low 32 bits are IPv4.
_EMBEDDING: Final = (ipaddress.IPv6Network("::/96"), ipaddress.IPv6Network("::ffff:0:0:0/96"),
                     _NAT64)  # fmt: skip
#: Never public, whatever the Python release says: the local-use NAT64 prefix (RFC 8215).
_NOT_PUBLIC: Final = (ipaddress.IPv6Network("64:ff9b:1::/48"),)
#: Printable ASCII without space: what an HTTP request line can carry.
_URL_CHARS: Final = frozenset(chr(c) for c in range(0x21, 0x7F))
_LOCAL_NAMES: Final = ("localhost", ".localhost", ".local", ".internal", ".home.arpa")

#: Resolves ``(host, port)`` to IP address strings.
Resolver = Callable[[str, int], Sequence[str]]


class TargetError(ValueError):
    """The webhook address cannot be used (with the reason)."""


class AddressRefusedError(TargetError):
    """The name resolves to an address that is not public."""


@dataclass(frozen=True)
class Target:
    """A checked webhook address."""

    scheme: str
    host: str
    port: int
    path: str  # path and query, at least "/"


def is_public(address: str) -> bool:
    """True if ``address`` is a public unicast IP address (see the module docstring)."""
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = [ip.ipv4_mapped, ip.sixtofour, *(ip.teredo or ())]
        if any(ip in net for net in _EMBEDDING):
            embedded.append(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
        if any(e is not None and not is_public(str(e)) for e in embedded):
            return False
        if ip.is_site_local or any(ip in net for net in _NOT_PUBLIC):
            return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified)


#: Never reachable, not even for a host the operator allowed (cloud metadata services): the
#: link-local ranges hold the AWS, GCP and Azure ones, the rest are AWS IPv6 and Alibaba Cloud.
_METADATA: Final = (ipaddress.ip_network("169.254.0.0/16"), ipaddress.ip_network("fe80::/10"),
                    ipaddress.ip_network("fd00:ec2::254/128"),
                    ipaddress.ip_network("100.100.100.200/32"))  # fmt: skip


def never_reachable(address: str) -> bool:
    """True for an address no outbound request may use, even to an allowed private host.

    Link-local and cloud metadata addresses (also written as IPv4-mapped IPv6), the
    unspecified address and multicast: the operator's private-host allow-list
    (``TLO_OIDC_PRIVATE_HOSTS``) never opens them (T32).
    """
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (ip.is_unspecified or ip.is_multicast
            or any(ip.version == net.version and ip in net for net in _METADATA))  # fmt: skip


def literal_address(host: str) -> str | None:
    """The IP address ``host`` spells, also in the short or numeric IPv4 forms, else None.

    Resolvers accept ``127.1``, ``0x7f.0.0.1`` or ``2130706433`` for ``127.0.0.1``
    (``inet_aton`` forms), which :func:`ipaddress.ip_address` does not read: both are checked.
    """
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    try:
        return socket.inet_ntoa(socket.inet_aton(host))
    except OSError:
        return None


def parse_target(url: str, *, allow_http: bool = False,
                 private_hosts: Collection[str] = ()) -> Target:  # fmt: skip
    """Check a webhook URL as it is saved (also used for identity provider addresses).

    ``private_hosts`` (the operator's ``TLO_OIDC_PRIVATE_HOSTS`` for a self-hosted identity
    provider, never a tenant's choice) lists lower-case host names that may be local names or
    private addresses; metadata addresses stay refused (:func:`never_reachable`).

    Raises:
        TargetError: With the reason, for any address a webhook must not use.
    """
    if len(url) > MAX_URL:
        raise TargetError(f"the address is longer than {MAX_URL} characters")
    if not set(url) <= _URL_CHARS:
        raise TargetError(
            "the address must be printable ASCII without spaces "
            "(percent-encode other characters, xn-- for international names)"
        )
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise TargetError("not a valid address") from None
    schemes = ("https", "http") if allow_http else ("https",)
    if parts.scheme not in schemes:
        raise TargetError("the address must start with https://")
    if parts.username is not None or parts.password is not None:
        raise TargetError("the address must not contain a user name or password")
    host = (parts.hostname or "").rstrip(".")
    if not host:
        raise TargetError("the address has no host")
    if parts.fragment:
        raise TargetError("the address must not contain a fragment")
    if len(host) > 253 or any(len(label) > 63 for label in host.split(".")):
        raise TargetError("the host name is too long")
    lowered = host.lower()
    allow_private = lowered in private_hosts
    if not allow_private and (lowered == "localhost" or lowered.endswith(_LOCAL_NAMES)):
        raise TargetError("the address must be reachable on the internet")
    literal = literal_address(host)
    if literal is not None and never_reachable(literal):
        raise TargetError("the address must be reachable on the internet")
    if literal is not None and not allow_private and not is_public(literal):
        raise TargetError("the address must be reachable on the internet")
    if literal is None and "." not in lowered and not allow_private:
        raise TargetError("the address must name a full domain (e.g. hooks.example.com)")
    if port is not None and not (port == 443 or port >= 1024
                                 or (port == 80 and parts.scheme == "http")):  # fmt: skip
        raise TargetError("the port must be 443 or from 1024 up")
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    default = 443 if parts.scheme == "https" else 80
    target = Target(parts.scheme, lowered, port or default, path)
    if len(canonical_url(target)) > MAX_URL:
        raise TargetError(f"the address is longer than {MAX_URL} characters")
    return target


def canonical_url(target: Target) -> str:
    """The URL stored for ``target``: lower-case host, default port left out."""
    host = f"[{target.host}]" if ":" in target.host else target.host
    default = 443 if target.scheme == "https" else 80
    port = "" if target.port == default else f":{target.port}"
    return f"{target.scheme}://{host}{port}{target.path}"


def system_resolver(host: str, port: int) -> list[str]:
    """The IP addresses of ``host`` from the system resolver (TCP), in its order.

    Raises:
        TargetError: When the name does not resolve.
    """
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise TargetError("the name does not resolve") from None
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def pinned_address(target: Target, resolver: Resolver = system_resolver, *,
                   private_hosts: Collection[str] = ()) -> str:  # fmt: skip
    """Resolve the target once and return the address to connect to.

    Every address of the name must be public (unless the host is in ``private_hosts``; a
    metadata address is refused even then): a name that mixes public and private addresses
    is refused (it could be used to reach the internal network). The first IPv4 address is
    preferred (hosts often lack IPv6 egress), else the first address.

    Raises:
        TargetError: When the name does not resolve.
        AddressRefusedError: When an address is not public.
    """
    addresses = list(resolver(target.host, target.port))
    if not addresses:
        raise TargetError("the name does not resolve")
    if any(never_reachable(a) for a in addresses) or (
        target.host not in private_hosts and not all(is_public(a) for a in addresses)
    ):
        raise AddressRefusedError("the address is not public")
    return next((a for a in addresses if ":" not in a), addresses[0])
