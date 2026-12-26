"""Tests for signed webhooks (plan step P2.20; IN-01, SE-02, SE-05; ADR-0053).

Acceptance criteria: webhook signatures are verified by a reference verifier written in these
tests (not the one of the API); retries and the dead letter are covered; private addresses and
DNS rebinding are refused.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import http.server
import json
import logging
import re
import secrets
import socket
import threading
import time
import tomllib
import uuid
from collections.abc import Iterator, Mapping, Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any, ClassVar

import anyio
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import SecretStr, ValidationError
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session
from test_plans import Tenant
from tlo_api.db.models import WebhookSubscriptionRow
from tlo_api.db.session import tenant_session
from tlo_api.main import deliver_webhooks
from tlo_api.settings import Environment, Settings
from tlo_api.webhooks.delivery import (
    BACKOFF,
    MAX_ATTEMPTS,
    Deliverer,
    LookupBusyError,
    Outcome,
    post_pinned,
    resolve_within,
)
from tlo_api.webhooks.events import EventType, emit
from tlo_api.webhooks.routes import MAX_TOTAL
from tlo_api.webhooks.signing import HEADER, TOLERANCE_S, derive_secret, signature
from tlo_api.webhooks.targets import (
    AddressRefusedError,
    Target,
    TargetError,
    canonical_url,
    is_public,
    parse_target,
    pinned_address,
)

ROOT = Path(__file__).resolve().parents[3]
PUBLIC = "93.184.215.14"
OTHER_PUBLIC = "93.184.215.15"


# --- the reference verifier: what a receiver writes, from the documentation only ---------------


class RefusedError(Exception):
    """The reference verifier refuses a delivery."""


def verify(secret: str, header: str, body: bytes, now: int, tolerance_s: int = 300) -> int:
    """Check a ``TLO-Signature`` header as docs/api.md (Webhooks) describes it; returns ``t``.

    Written from the documented scheme, without importing :mod:`tlo_api.webhooks.signing`.
    """
    fields: dict[str, list[str]] = {}
    for part in header.split(","):
        name, sep, value = part.strip().partition("=")
        if not sep:
            raise RefusedError("malformed header")
        fields.setdefault(name, []).append(value)
    if len(fields.get("t", [])) != 1 or not fields.get("v1"):
        raise RefusedError("missing t or v1")
    if not re.fullmatch(r"[0-9]{1,12}", fields["t"][0]):
        raise RefusedError("bad timestamp")
    stamp = int(fields["t"][0])
    if abs(now - stamp) > tolerance_s:
        raise RefusedError("too old or too new")
    expected = hmac.new(secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, v) for v in fields["v1"]):
        raise RefusedError("bad signature")
    return stamp


SECRET = "whsec_" + "a" * 43


@pytest.mark.req("IN-01")
@pytest.mark.req("SE-05")
@given(body=st.binary(max_size=2000), stamp=st.integers(1_000_000_000, 4_000_000_000))
def test_the_reference_verifier_accepts_every_signature(body: bytes, stamp: int) -> None:
    header = signature(SECRET, stamp, body)
    assert verify(SECRET, header, body, now=stamp) == stamp
    assert verify(SECRET, header, body, now=stamp + TOLERANCE_S) == stamp


@pytest.mark.req("SE-05")
@given(body=st.binary(min_size=1, max_size=500), flip=st.integers(0, 499))
def test_a_changed_body_secret_or_time_is_refused(body: bytes, flip: int) -> None:
    header = signature(SECRET, 1_700_000_000, body)
    changed = bytearray(body)
    changed[flip % len(body)] ^= 0x01
    for secret, data, now in ((SECRET, bytes(changed), 1_700_000_000),
                              (SECRET[:-1] + "b", body, 1_700_000_000),
                              (SECRET, body, 1_700_000_000 + TOLERANCE_S + 1),
                              (SECRET, body, 1_700_000_000 - TOLERANCE_S - 1)):  # fmt: skip
        with pytest.raises(RefusedError):
            verify(secret, header, data, now=now)


def test_secrets_differ_per_key_subscription_and_version() -> None:
    key = secrets.token_bytes(32)
    first = derive_secret(key, "s1", 1)
    assert first == derive_secret(key, "s1", 1)
    assert re.fullmatch(r"whsec_[A-Za-z0-9_-]{43}", first)
    others = {derive_secret(key, "s1", 2), derive_secret(key, "s2", 1),
              derive_secret(secrets.token_bytes(32), "s1", 1)}  # fmt: skip
    assert first not in others
    assert len(others) == 3


@pytest.mark.req("SE-05")
def test_the_secret_scanner_finds_a_leaked_webhook_secret() -> None:
    config = tomllib.loads((ROOT / ".gitleaks.toml").read_text(encoding="utf-8"))
    (rule,) = [r for r in config["rules"] if r["id"] == "tlo-webhook-secret"]
    leaked = derive_secret(secrets.token_bytes(32), str(uuid.uuid4()), 1)
    assert re.search(rule["regex"], f"WEBHOOK_SECRET={leaked}")
    assert rule["keywords"] == ["whsec_"]


# --- SSRF -------------------------------------------------------------------------------------


@pytest.mark.req("SE-05")
@pytest.mark.parametrize("address", [
    "10.0.0.1", "172.16.5.4", "192.168.1.1", "127.0.0.1", "0.0.0.0", "169.254.169.254",  # noqa: S104
    "100.64.0.1", "192.0.2.10", "198.18.0.1", "224.0.0.1", "255.255.255.255", "::1", "::",
    "fe80::1", "fc00::1", "ff02::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1", "2002:0a00:0001::1",
    "2001:0:4136:e378:8000:63bf:f5ff:fffe", "64:ff9b::a9fe:a9fe", "2001:db8::1",
    "::7f00:1", "::a9fe:a9fe", "::ffff:0:a00:1", "fec0::1", "240.0.0.1", "64:ff9b:1::a00:1",
])  # fmt: skip
def test_private_and_special_addresses_are_not_public(address: str) -> None:
    assert not is_public(address)


@pytest.mark.parametrize("address", [PUBLIC, "8.8.8.8", "2606:4700:4700::1111"])
def test_internet_addresses_are_public(address: str) -> None:
    assert is_public(address)


@pytest.mark.req("SE-05")
@pytest.mark.parametrize("url", [
    "http://hooks.example.com/x", "ftp://hooks.example.com/", "https://user:pw@example.com/",
    "https://example.com/#frag", "https:///path", "https://localhost/", "https://LOCALHOST./",
    "https://api.localhost/", "https://printer.local/", "https://db.internal/",
    "https://router.home.arpa/", "https://10.1.2.3/", "https://[::1]/", "https://127.1/",
    "https://2130706433/", "https://0x7f.0.0.1/",
    "https://169.254.169.254/latest/meta-data", "https://[::ffff:192.168.0.1]/",
    "https://example.com:99999/", "https://example.com/" + "x" * 2048,
    "https://hooks.example.com/lieferung-\u00e4", "https://hooks.example.com/a b",
    "https://hooks.example.com/a\tb", "https://b\u00fccher.example/", "https://db/",
    "https://postgres:5432/", "https://hooks.example.com:22/", "https://[::7f00:1]/",
    "https://" + "a" * 64 + ".example.com/", "https://" + "abc." * 63 + "com/",
])  # fmt: skip
def test_unusable_addresses_are_refused_when_saved(url: str) -> None:
    with pytest.raises(TargetError):
        parse_target(url)


def test_a_public_address_is_parsed() -> None:
    assert parse_target("https://Hooks.Example.com./in?x=1") == Target(
        "https", "hooks.example.com", 443, "/in?x=1")  # fmt: skip
    assert parse_target("https://hooks.example.com:8443") == Target(
        "https", "hooks.example.com", 8443, "/")  # fmt: skip
    assert parse_target("http://hooks.example.com/", allow_http=True).port == 80
    assert canonical_url(parse_target("https://Hooks.Example.com:443/in?x=%C3%A4")) == (
        "https://hooks.example.com/in?x=%C3%A4")  # fmt: skip
    assert canonical_url(parse_target("https://[2606:4700::1]:8443")) == (
        "https://[2606:4700::1]:8443/")  # fmt: skip


@pytest.mark.req("SE-05")
def test_a_name_with_any_private_address_is_refused() -> None:
    target = parse_target("https://hooks.example.com/")
    assert pinned_address(target, lambda h, p: [PUBLIC, OTHER_PUBLIC]) == PUBLIC
    assert pinned_address(target, lambda h, p: ["2606:4700::1", OTHER_PUBLIC]) == OTHER_PUBLIC
    for answer in ([PUBLIC, "10.0.0.7"], ["127.0.0.1"], ["::ffff:169.254.169.254", PUBLIC]):
        with pytest.raises(AddressRefusedError):
            pinned_address(target, lambda h, p, a=answer: a)
    with pytest.raises(TargetError):
        pinned_address(target, lambda h, p: [])


def test_the_settings_refuse_a_short_key_and_http_in_production() -> None:
    with pytest.raises(ValidationError, match="at least 32"):
        Settings(env=Environment.TEST, webhook_signing_key=SecretStr("short"))
    with pytest.raises(ValidationError):
        Settings(env=Environment.TEST, webhook_timeout_s=60)
    with pytest.raises(ValidationError, match="development only"):
        Settings(env=Environment.PRODUCTION, webhook_allow_http=True)
    assert Settings(
        env=Environment.TEST, webhook_signing_key=SecretStr(secrets.token_urlsafe(32))
    ).webhook_signing_key


# --- the pinned transport, against a local server ----------------------------------------------


class _Receiver(http.server.BaseHTTPRequestHandler):
    seen: ClassVar[list[tuple[str, dict[str, str], bytes]]] = []
    answer = 204

    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        self.seen.append((self.path, dict(self.headers), self.rfile.read(length)))
        self.send_response(self.answer)
        if self.answer == 302:
            self.send_header("Location", "http://127.0.0.1:1/elsewhere")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args: Any) -> None:
        """Quiet."""


@pytest.fixture
def receiver() -> Iterator[http.server.HTTPServer]:
    _Receiver.seen, _Receiver.answer = [], 204
    server = http.server.HTTPServer(("127.0.0.1", 0), _Receiver)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.mark.req("SE-05")
def test_the_transport_connects_to_the_pinned_address_and_follows_no_redirect(
    receiver: http.server.HTTPServer,
) -> None:
    port = receiver.server_address[1]
    # The name does not resolve at all: only the pinned address is used.
    target = Target("http", "hooks.invalid", port, "/in?x=1")
    assert post_pinned(target, "127.0.0.1", {"X-Test": "1"}, b'{"a":1}', 5) == 204
    path, headers, body = _Receiver.seen[0]
    assert (path, body, headers["Host"], headers["X-Test"]) == (
        "/in?x=1", b'{"a":1}', f"hooks.invalid:{port}", "1")  # fmt: skip
    _Receiver.answer = 302
    assert post_pinned(target, "127.0.0.1", {}, b"{}", 5) == 302
    assert len(_Receiver.seen) == 2  # the redirect was not followed


class _Trickle(http.server.BaseHTTPRequestHandler):
    """Answers one byte every 0.2 s, for ever: each read meets its socket timeout."""

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers["Content-Length"]))
        try:
            self.wfile.write(b"HTTP/1.1 200 OK\r\nX-Slow: ")
            for _ in range(600):
                self.wfile.write(b"a")
                self.wfile.flush()
                time.sleep(0.2)
        except OSError:
            return  # the client hung up: what the test wants

    def log_message(self, *args: Any) -> None:
        """Quiet."""


@pytest.mark.req("SE-05")
def test_a_receiver_answering_byte_by_byte_meets_the_deadline() -> None:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Trickle)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target("http", "hooks.invalid", server.server_address[1], "/")
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            post_pinned(target, "127.0.0.1", {}, b"{}", 1.0)
        assert time.monotonic() - started < 3
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.req("SE-05")
def test_a_tls_handshake_sent_byte_by_byte_meets_the_deadline() -> None:
    listener = socket.create_server(("127.0.0.1", 0))
    stop = threading.Event()

    def trickle() -> None:
        connection, _ = listener.accept()
        with connection, contextlib.suppress(OSError):
            # A TLS handshake record announced as 16 KiB, then sent one byte at a time.
            connection.sendall(b"\x16\x03\x03\x40\x00")
            while not stop.is_set():
                connection.sendall(b"\x02")
                time.sleep(0.2)

    threading.Thread(target=trickle, daemon=True).start()
    try:
        target = Target("https", "hooks.example.com", listener.getsockname()[1], "/")
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            post_pinned(target, "127.0.0.1", {}, b"{}", 1.0)
        assert time.monotonic() - started < 3
    finally:
        stop.set()
        listener.close()


def test_a_tenant_has_one_name_lookup_at_a_time() -> None:
    release = threading.Event()

    def hanging(host: str, port: int) -> list[str]:
        release.wait(5)
        return [PUBLIC]

    try:
        with pytest.raises(TimeoutError):
            resolve_within(hanging, "slow.example.com", 443, 0.1, owner="tenant-a")
        with pytest.raises(LookupBusyError):  # its first lookup still runs
            resolve_within(hanging, "slow.example.com", 443, 0.1, owner="tenant-a")
        quick = resolve_within(lambda h, p: [PUBLIC], "hooks.example.com", 443, 1,
                               owner="tenant-b")  # fmt: skip
        assert quick == [PUBLIC]  # another tenant is not held up
    finally:
        release.set()
    time.sleep(0.2)
    assert resolve_within(lambda h, p: [PUBLIC], "x.example.com", 443, 1, owner="tenant-a")


def test_a_slow_name_lookup_meets_the_deadline() -> None:
    def slow(host: str, port: int) -> list[str]:
        time.sleep(1.5)
        return [PUBLIC]

    started = time.monotonic()
    with pytest.raises(TimeoutError):
        resolve_within(slow, "hooks.example.com", 443, 0.2)
    assert time.monotonic() - started < 1
    quick = resolve_within(lambda h, p: [PUBLIC], "hooks.example.com", 443, 1, owner="other")
    assert quick == [PUBLIC]


class _FakeDeliverer:
    def __init__(self) -> None:
        self.sent, self.purged = 0, 0

    def run_once(self) -> int:
        self.sent += 1
        if self.sent == 1:
            raise RuntimeError("database gone")
        return 0

    def purge(self) -> int:
        self.purged += 1
        raise RuntimeError("database gone")


def test_the_worker_loop_survives_failures_and_purges_on_schedule(
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = _FakeDeliverer()

    async def run() -> None:
        with anyio.move_on_after(1):
            await deliver_webhooks(fake, every_s=0.05, purge_every=3)  # type: ignore[arg-type]

    with caplog.at_level(logging.ERROR, logger="tlo_api"):
        anyio.run(run)
    assert fake.sent >= 6  # went on after the failed first turn
    assert fake.purged == -(-fake.sent // 3)  # turns 0, 3, 6 ...: also after a failed delivery
    assert "webhook delivery turn failed" in caplog.text
    assert "webhook purge turn failed" in caplog.text
    assert "database gone" not in caplog.text  # the error type only


# --- with a database ---------------------------------------------------------------------------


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


class Receiver:
    """A fake receiver: records each request and answers from a script."""

    def __init__(self, *answers: int | BaseException) -> None:
        self.answers = list(answers) or [204]
        self.calls: list[tuple[Target, str, dict[str, str], bytes]] = []

    def __call__(self, target: Target, address: str, headers: Mapping[str, str], body: bytes,
                 timeout_s: float) -> int:  # fmt: skip
        self.calls.append((target, address, dict(headers), body))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, BaseException):
            raise answer
        return answer


class Resolver:
    """A fake DNS: returns each answer in turn (the last one again and again)."""

    def __init__(self, *answers: Sequence[str]) -> None:
        self.answers = list(answers) or [[PUBLIC]]
        self.asked = 0

    def __call__(self, host: str, port: int) -> Sequence[str]:
        self.asked += 1
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


NOW = 1_800_000_000


class Hooks:
    """A tenant with webhooks switched on and a deliverer with a fake network."""

    def __init__(self, engines: tuple[Engine, Engine], receiver: Receiver | None = None,
                 resolver: Resolver | None = None) -> None:  # fmt: skip
        self.owner, self.api = engines
        self.key = secrets.token_urlsafe(32)
        self.tenant = Tenant(engines, webhook_signing_key=SecretStr(self.key))
        self.client, self.admin = self.tenant.client, self.tenant.admin
        self.receiver, self.resolver = receiver or Receiver(), resolver or Resolver()
        # The database is shared by the tests of this module and the worker reads due
        # deliveries of every tenant: first send what earlier tests left due.
        drain = Deliverer(self.api, b"-", timeout_s=5, resolver=lambda h, p: [PUBLIC],
                          transport=lambda *_: 204)  # fmt: skip
        while drain.run_once(limit=1000):
            pass
        self.deliverer = Deliverer(self.api, self.key.encode(), timeout_s=5,
                                   resolver=self.resolver, transport=self.receiver,
                                   clock=lambda: NOW)  # fmt: skip

    def subscribe(self, url: str = "https://hooks.example.com/tlo", **extra: Any) -> Any:
        body = {"label": "TMS test", "url": url, "events": ["plan.ready"], **extra}
        answer = self.client.post("/v1/webhooks", headers=self.admin, json=body)
        assert answer.status_code == 201, answer.text
        return answer.json()

    def emit(self, data: dict[str, Any] | None = None) -> int:
        with tenant_session(self.api, self.tenant.id, "test") as session:
            return emit(session, self.tenant.id, EventType.PLAN_READY, data or {"plan_id": "p"})

    def deliveries(self, subscription_id: str) -> list[dict[str, Any]]:
        answer = self.client.get(f"/v1/webhooks/{subscription_id}/deliveries", headers=self.admin)
        assert answer.status_code == 200, answer.text
        result: list[dict[str, Any]] = answer.json()
        return result

    def sql(self, statement: str, **params: Any) -> Any:
        """Run SQL as the owner inside this tenant (to move times, as a test clock would).

        The owner also sees due and old rows of every tenant (the ``owner_due`` and
        ``owner_purge`` policies of migration 0006): statements filter on ``app.tenant_id``.
        """
        with Session(self.owner) as session, session.begin():
            session.execute(text("SELECT set_config('app.tenant_id', :t, true), "
                                 "set_config('app.actor', 'test', true)"),
                            {"t": str(self.tenant.id)})  # fmt: skip
            return session.execute(text(statement), params).all()

    def make_due(self) -> None:
        self.sql("UPDATE webhook_deliveries SET next_attempt_at = now() - interval '1 second' "
                 "WHERE status = 'pending' AND tenant_id = current_setting('app.tenant_id')::uuid "
                 "RETURNING id")  # fmt: skip


@pytest.mark.req("IN-01")
@pytest.mark.req("SE-05")
def test_a_stored_plan_is_delivered_signed_to_its_webhook(engines: tuple[Engine, Engine]) -> None:
    hooks = Hooks(engines)
    created = hooks.subscribe()
    assert created["secret"].startswith("whsec_")
    listed = hooks.client.get("/v1/webhooks", headers=hooks.admin).json()
    assert [w["id"] for w in listed] == [created["id"]]
    assert "secret" not in listed[0]
    acme = hooks.tenant
    vehicle_id, list_id = acme.vehicle(), acme.load_list()
    plan = acme.compute(acme.admin, vehicle_id, list_id)
    assert plan.status_code == 201, plan.text
    assert hooks.deliverer.run_once() == 1
    ((target, address, headers, body),) = hooks.receiver.calls
    assert (target.host, target.path, address) == ("hooks.example.com", "/tlo", PUBLIC)
    assert verify(created["secret"], headers[HEADER], body, now=NOW) == NOW
    event = json.loads(body)
    assert event["type"] == headers["TLO-Event-Type"] == "plan.ready"
    assert event["id"] == headers["TLO-Event-Id"]
    assert event["data"] == {"plan_id": plan.json()["id"], "status": "validated",
                             "vehicle_id": vehicle_id, "load_list_id": list_id}  # fmt: skip
    (delivery,) = hooks.deliveries(created["id"])
    assert (delivery["status"], delivery["attempts"], delivery["last_status"]) == (
        "delivered", 1, 204)  # fmt: skip
    assert hooks.deliverer.run_once() == 0  # nothing is sent twice


@pytest.mark.req("IN-01")
def test_failures_are_retried_with_backoff_then_dead(engines: tuple[Engine, Engine]) -> None:
    hooks = Hooks(engines, Receiver(500, TimeoutError(), OSError(), 503, 429, 302, 500))
    created = hooks.subscribe()
    assert hooks.emit() == 1
    for attempt in range(1, MAX_ATTEMPTS + 1):
        assert hooks.deliverer.run_once() == 1
        ((status, waits),) = hooks.sql(
            "SELECT status, extract(epoch FROM next_attempt_at - now()) FROM webhook_deliveries "
            "WHERE tenant_id = current_setting('app.tenant_id')::uuid")  # fmt: skip
        if attempt < MAX_ATTEMPTS:
            assert status == "pending"
            expected = BACKOFF[attempt - 1].total_seconds()
            assert expected - 30 < float(waits) <= expected, attempt
            assert hooks.deliverer.run_once() == 0  # not due yet
            hooks.make_due()
    (delivery,) = hooks.deliveries(created["id"])
    assert (delivery["status"], delivery["attempts"], delivery["last_status"]) == (
        "dead", MAX_ATTEMPTS, 500)  # fmt: skip
    assert len(hooks.receiver.calls) == MAX_ATTEMPTS
    hooks.make_due()
    assert hooks.deliverer.run_once() == 0  # dead letters are never sent again by themselves
    resent = hooks.client.post(f"/v1/webhooks/deliveries/{delivery['id']}/resend",
                               headers=hooks.admin)  # fmt: skip
    assert resent.status_code == 202, resent.text
    hooks.receiver.answers = [200]
    assert hooks.deliverer.run_once() == 1
    first, second = hooks.receiver.calls[0][2], hooks.receiver.calls[-1][2]
    assert first["TLO-Event-Id"] == second["TLO-Event-Id"]  # the receiver can deduplicate
    states = [d["status"] for d in hooks.deliveries(created["id"])]
    assert sorted(states) == ["dead", "delivered"]


@pytest.mark.req("SE-05")
def test_errors_are_recorded_as_codes(engines: tuple[Engine, Engine]) -> None:
    import ssl

    hooks = Hooks(engines, Receiver(TimeoutError("secret detail"), ssl.SSLError("x"),
                                    ConnectionRefusedError("y"), UnicodeEncodeError(
                                        "ascii", "\u00e4", 0, 1, "z"),
                                    RuntimeError("w")))  # fmt: skip
    created = hooks.subscribe()
    hooks.emit()
    codes = []
    for _ in range(5):
        hooks.deliverer.run_once()
        codes.append(hooks.deliveries(created["id"])[0]["last_error"])
        hooks.make_due()
    assert codes == ["timeout", "tls_failed", "connection_failed", "request_invalid",
                     "send_failed"]  # fmt: skip


@pytest.mark.req("SE-05")
def test_dns_rebinding_cannot_reach_a_private_address(engines: tuple[Engine, Engine]) -> None:
    # First answer public, every later one private: a rebinding attack.
    resolver = Resolver([PUBLIC], ["10.0.0.5"])
    hooks = Hooks(engines, resolver=resolver)
    created = hooks.subscribe()
    hooks.emit()
    hooks.deliverer.run_once()
    ((_, address, _, _),) = hooks.receiver.calls
    assert (address, resolver.asked) == (PUBLIC, 1)  # resolved once, connected there
    hooks.emit()
    hooks.deliverer.run_once()
    assert len(hooks.receiver.calls) == 1  # the private answer is never connected to
    latest = hooks.deliveries(created["id"])[0]
    assert (latest["status"], latest["last_error"]) == ("pending", "address_refused")
    hooks.resolver.answers = [[OTHER_PUBLIC, "192.168.0.1"]]
    hooks.make_due()
    hooks.deliverer.run_once()
    assert len(hooks.receiver.calls) == 1  # mixed answers are refused too


@pytest.mark.req("SE-05")
def test_private_targets_are_refused_when_saved(engines: tuple[Engine, Engine]) -> None:
    hooks = Hooks(engines)
    for url in ("https://10.0.0.1/hook", "https://localhost/hook", "http://hooks.example.com/",
                "https://169.254.169.254/", "https://u:p@hooks.example.com/"):  # fmt: skip
        answer = hooks.client.post("/v1/webhooks", headers=hooks.admin, json={
            "label": "x", "url": url, "events": ["plan.ready"]})  # fmt: skip
        assert answer.status_code == 422, url
    twice = hooks.client.post(
        "/v1/webhooks",
        headers=hooks.admin,
        json={"label": "x", "url": "https://hooks.example.com/", "events": ["plan.ready"] * 2},
    )
    assert twice.status_code == 422


@pytest.mark.req("IN-01")
def test_a_disabled_webhook_gets_nothing_more(engines: tuple[Engine, Engine]) -> None:
    hooks = Hooks(engines)
    created = hooks.subscribe()
    hooks.emit()
    path = f"/v1/webhooks/{created['id']}"
    assert hooks.client.post(f"{path}/disable", headers=hooks.admin).status_code == 204
    (delivery,) = hooks.deliveries(created["id"])  # dead at once, before any worker turn
    assert (delivery["status"], delivery["last_error"]) == ("dead", "subscription_disabled")
    assert hooks.deliverer.run_once() == 0
    assert not hooks.receiver.calls
    assert hooks.emit() == 0
    assert hooks.client.post(f"{path}/rotate-secret", headers=hooks.admin).status_code == 409
    resend = hooks.client.post(f"/v1/webhooks/deliveries/{delivery['id']}/resend",
                               headers=hooks.admin)  # fmt: skip
    assert resend.status_code == 409


@pytest.mark.req("SE-05")
def test_a_rotated_secret_signs_from_then_on(engines: tuple[Engine, Engine]) -> None:
    hooks = Hooks(engines)
    created = hooks.subscribe()
    rotated = hooks.client.post(f"/v1/webhooks/{created['id']}/rotate-secret",
                                headers=hooks.admin)  # fmt: skip
    assert rotated.status_code == 200, rotated.text
    new = rotated.json()
    assert new["secret_version"] == 2
    assert new["secret"] != created["secret"]
    hooks.emit()
    hooks.deliverer.run_once()
    ((_, _, headers, body),) = hooks.receiver.calls
    assert verify(new["secret"], headers[HEADER], body, now=NOW) == NOW
    with pytest.raises(RefusedError):
        verify(created["secret"], headers[HEADER], body, now=NOW)


@pytest.mark.req("IN-01")
def test_a_tenant_has_at_most_20_active_webhooks(engines: tuple[Engine, Engine]) -> None:
    hooks = Hooks(engines)
    first = [hooks.subscribe(f"https://h{n}.example.com/") for n in range(20)]
    extra = {"label": "x", "url": "https://h.example.com/", "events": ["plan.ready"]}
    assert hooks.client.post("/v1/webhooks", headers=hooks.admin, json=extra).status_code == 409
    hooks.client.post(f"/v1/webhooks/{first[0]['id']}/disable", headers=hooks.admin)
    assert hooks.client.post("/v1/webhooks", headers=hooks.admin, json=extra).status_code == 201
    # Disabled webhooks count towards a total of 200 (create-and-disable cannot go on forever).
    with tenant_session(hooks.api, hooks.tenant.id, "test") as session:
        session.add_all(WebhookSubscriptionRow(tenant_id=hooks.tenant.id, label="old",
                                               url="https://old.example.com/",
                                               events=["plan.ready"], active=False)
                        for _ in range(MAX_TOTAL - 21))  # fmt: skip
    hooks.client.post(f"/v1/webhooks/{first[1]['id']}/disable", headers=hooks.admin)
    refused = hooks.client.post("/v1/webhooks", headers=hooks.admin, json=extra)
    assert refused.status_code == 409
    assert "disabled ones included" in refused.json()["error"]["message"]
    listed = hooks.client.get("/v1/webhooks", headers=hooks.admin).json()
    assert len(listed) == MAX_TOTAL
    assert all(w["active"] for w in listed[:19])


@pytest.mark.req("SE-02")
def test_webhooks_follow_roles_and_tenants(engines: tuple[Engine, Engine]) -> None:
    acme, other = Hooks(engines), Hooks(engines)
    created = acme.subscribe(events=["plan.ready", "loading.finished"])
    planner = acme.tenant.user("planner-1", "planner")
    assert acme.client.get("/v1/webhooks", headers=planner).status_code == 403
    assert other.client.get("/v1/webhooks", headers=other.admin).json() == []
    for path in (f"/v1/webhooks/{created['id']}/disable",
                 f"/v1/webhooks/{created['id']}/rotate-secret"):  # fmt: skip
        assert other.client.post(path, headers=other.admin).status_code == 404
    assert other.emit() == 0  # another tenant's event never reaches this webhook
    acme.emit()
    (delivery,) = acme.deliveries(created["id"])
    gone = other.client.post(f"/v1/webhooks/deliveries/{delivery['id']}/resend",
                             headers=other.admin)  # fmt: skip
    assert gone.status_code == 404


@pytest.mark.req("PD-01")
def test_finished_deliveries_are_purged_after_30_days(engines: tuple[Engine, Engine]) -> None:
    hooks = Hooks(engines)
    hooks.subscribe()
    hooks.emit()
    hooks.emit()
    hooks.deliverer.run_once()
    hooks.emit()  # still pending: kept whatever its age
    hooks.sql("UPDATE webhook_deliveries SET created_at = now() - interval '31 days' "
              "WHERE tenant_id = current_setting('app.tenant_id')::uuid RETURNING id")  # fmt: skip
    assert hooks.deliverer.purge() >= 2
    ((left,),) = hooks.sql("SELECT count(*) FROM webhook_deliveries "
                           "WHERE tenant_id = current_setting('app.tenant_id')::uuid")  # fmt: skip
    assert left == 1


@pytest.mark.req("IN-01")
def test_webhooks_answer_503_without_a_signing_key(engines: tuple[Engine, Engine]) -> None:
    acme = Tenant(engines)
    assert acme.client.get("/v1/webhooks", headers=acme.admin).status_code == 503
    assert acme.client.app.state.deliverer is None  # type: ignore[attr-defined]


@pytest.mark.req("IN-01")
def test_the_backoff_spans_about_a_day() -> None:
    assert MAX_ATTEMPTS == 7
    assert timedelta(hours=20) < sum(BACKOFF, timedelta()) < timedelta(hours=22)


@pytest.mark.req("IN-01")
def test_one_failing_delivery_neither_stops_the_turn_nor_loops_for_ever(
    engines: tuple[Engine, Engine],
) -> None:
    hooks = Hooks(engines)
    created = hooks.subscribe()
    hooks.emit()
    hooks.emit()
    record = hooks.deliverer._record
    calls = {"n": 0}

    def broken_once(*args: Any) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("worker bug")
        record(*args)

    hooks.deliverer._record = broken_once  # type: ignore[method-assign]
    assert hooks.deliverer.run_once() == 2  # the second delivery was still sent
    states = sorted(d["status"] for d in hooks.deliveries(created["id"]))
    assert states == ["delivered", "pending"]

    def always_broken(*args: Any) -> None:
        raise RuntimeError("worker bug")

    hooks.deliverer._record = always_broken  # type: ignore[method-assign]
    for _ in range(MAX_ATTEMPTS):
        hooks.make_due()
        hooks.deliverer.run_once()
    stuck = [d for d in hooks.deliveries(created["id"]) if d["status"] != "delivered"]
    assert [(d["status"], d["attempts"], d["last_error"]) for d in stuck] == [
        ("dead", MAX_ATTEMPTS, "attempts_exhausted")]  # fmt: skip


@pytest.mark.req("IN-01")
def test_a_lease_is_taken_once_and_a_stale_result_is_ignored(
    engines: tuple[Engine, Engine],
) -> None:
    hooks = Hooks(engines)
    created = hooks.subscribe()
    hooks.emit()
    (due,) = hooks.sql("SELECT tenant_id, id FROM webhook_deliveries WHERE "
                       "tenant_id = current_setting('app.tenant_id')::uuid")  # fmt: skip
    first = hooks.deliverer._lease(*due)
    assert first is not None
    assert hooks.deliverer._lease(*due) is None  # leased: another worker skips it
    assert hooks.deliverer.run_once() == 0
    hooks.make_due()  # the lease ran out (the first worker hangs)
    second = hooks.deliverer._lease(*due)
    assert second is not None
    assert (first["attempt"], second["attempt"]) == (1, 2)
    hooks.deliverer._record(*due, 1, Outcome(status=200))  # the first worker comes back
    (delivery,) = hooks.deliveries(created["id"])
    assert delivery["status"] == "pending"  # its result is not taken
    hooks.deliverer._record(*due, 2, Outcome(status=200))
    (delivery,) = hooks.deliveries(created["id"])
    assert (delivery["status"], delivery["attempts"]) == ("delivered", 2)


def test_a_pending_delivery_cannot_be_resent(engines: tuple[Engine, Engine]) -> None:
    hooks = Hooks(engines)
    created = hooks.subscribe()
    hooks.emit()
    (delivery,) = hooks.deliveries(created["id"])
    resend = hooks.client.post(f"/v1/webhooks/deliveries/{delivery['id']}/resend",
                               headers=hooks.admin)  # fmt: skip
    assert resend.status_code == 409


@pytest.mark.req("SE-05")
def test_the_stored_address_is_canonical_and_its_query_hidden(
    engines: tuple[Engine, Engine],
) -> None:
    hooks = Hooks(engines)
    created = hooks.subscribe("https://Hooks.Example.com:443/in?token=abc")
    assert created["url"] == "https://hooks.example.com/in?..."
    ((url,),) = hooks.sql("SELECT url FROM webhook_subscriptions WHERE "
                          "tenant_id = current_setting('app.tenant_id')::uuid")  # fmt: skip
    assert url == "https://hooks.example.com/in?token=abc"
    hooks.emit()
    hooks.deliverer.run_once()
    ((target, _, _, _),) = hooks.receiver.calls
    assert target.path == "/in?token=abc"


@pytest.mark.req("SE-05")
def test_an_old_secret_or_a_disabled_webhook_cannot_come_back(
    engines: tuple[Engine, Engine],
) -> None:
    from sqlalchemy.exc import DBAPIError

    hooks = Hooks(engines)
    created = hooks.subscribe()
    hooks.client.post(f"/v1/webhooks/{created['id']}/rotate-secret", headers=hooks.admin)
    hooks.client.post(f"/v1/webhooks/{created['id']}/disable", headers=hooks.admin)
    for change in ("secret_version = 1", "active = true", "url = 'https://evil.example/'"):
        with (pytest.raises(DBAPIError),
              tenant_session(hooks.api, hooks.tenant.id, "test") as session):  # fmt: skip
            session.execute(text(f"UPDATE webhook_subscriptions SET {change}"))  # noqa: S608


@pytest.mark.req("IN-01")
def test_a_busy_lookup_pool_costs_no_attempt(engines: tuple[Engine, Engine]) -> None:
    from tlo_api.webhooks import delivery

    hooks = Hooks(engines)
    created = hooks.subscribe()
    hooks.emit()
    delivery._LOOKUPS_RUNNING[str(hooks.tenant.id)] = 1  # this tenant's lookup still runs
    try:
        assert hooks.deliverer.run_once() == 1
    finally:
        delivery._LOOKUPS_RUNNING.pop(str(hooks.tenant.id), None)
    (row,) = hooks.deliveries(created["id"])
    assert (row["status"], row["attempts"], row["last_error"]) == ("pending", 0, None)
    assert not hooks.receiver.calls
    hooks.make_due()
    hooks.deliverer.run_once()
    (row,) = hooks.deliveries(created["id"])
    assert (row["status"], row["attempts"]) == ("delivered", 1)


def test_webhooks_never_speak_tls_below_1_2(monkeypatch: pytest.MonkeyPatch) -> None:
    import ssl

    from tlo_api.webhooks import delivery

    seen: list[ssl.SSLContext] = []
    original = ssl.create_default_context

    def spy(*args: Any, **kwargs: Any) -> ssl.SSLContext:
        context = original(*args, **kwargs)
        seen.append(context)
        return context

    monkeypatch.setattr(delivery.ssl, "create_default_context", spy)
    listener = socket.create_server(("127.0.0.1", 0))
    try:
        target = Target("https", "hooks.example.com", listener.getsockname()[1], "/")
        with pytest.raises((OSError, TimeoutError)):
            post_pinned(target, "127.0.0.1", {}, b"{}", 0.5)
    finally:
        listener.close()
    assert seen[0].minimum_version >= ssl.TLSVersion.TLSv1_2
