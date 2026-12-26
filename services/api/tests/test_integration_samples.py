"""The code samples of the developer guide run against the API (plan step P2.21; IN-01).

Acceptance criterion: "The samples run against the API in CI". A real API server (uvicorn on
a free local port, PostgreSQL behind it) serves the samples of ``docs/integration/samples``
exactly as an integrator runs them: the Python samples with this interpreter in isolated
mode, the TypeScript samples with Node.js. The webhook verifiers check real signed
deliveries of the API.

Node.js is optional locally (the TypeScript cases are skipped without it) and required in CI
(``REQUIRE_SAMPLE_RUNTIMES=1``).
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from pydantic import SecretStr
from sqlalchemy import Engine
from tlo_api.auth.admin import create_tenant
from tlo_api.db.session import tenant_session
from tlo_api.main import create_app
from tlo_api.settings import Environment, Settings
from tlo_api.webhooks.delivery import Deliverer
from tlo_api.webhooks.events import EventType, emit
from tlo_api.webhooks.targets import Target

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = ROOT / "docs" / "integration" / "samples"
PYTHON_CLIENT = SAMPLES / "python" / "tlo_client.py"
PYTHON_VERIFIER = SAMPLES / "python" / "verify_webhook.py"
TS_CLIENT = SAMPLES / "typescript" / "tlo-client.ts"
TS_VERIFIER = SAMPLES / "typescript" / "verify-webhook.ts"


def node() -> str:
    """Node.js 24.2 or later, or skip (fail when the runtimes are required).

    24.2 runs TypeScript files and knows ``import.meta.main``.
    """
    found = shutil.which("node")
    version = ""
    if found is not None:
        version = subprocess.run([found, "--version"], capture_output=True, text=True,
                                 timeout=30, check=False).stdout.strip()  # fmt: skip
        major, minor = (int(n) for n in version.lstrip("v").split(".")[:2])
        if (major, minor) >= (24, 2):
            return found
    if os.environ.get("REQUIRE_SAMPLE_RUNTIMES") == "1":
        raise RuntimeError(f"REQUIRE_SAMPLE_RUNTIMES=1 needs Node.js >= 24.2 (found {version!r})")
    pytest.skip("Node.js 24.2 or later is not installed")


def run(command: list[str], env: Mapping[str, str] | None = None,
        stdin: str | None = None) -> Any:  # fmt: skip
    """Run a sample and return the JSON it printed."""
    done = subprocess.run(command, input=stdin, capture_output=True, text=True, timeout=120,
                          env={**os.environ, **(env or {})}, check=False)  # fmt: skip
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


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


class Live:
    """A running API server with a tenant, an API key and a webhook."""

    def __init__(self, engines: tuple[Engine, Engine]) -> None:
        owner, self.api = engines
        self.signing_key = secrets.token_urlsafe(32)
        settings = Settings(env=Environment.TEST, login_rate_per_min=1000,
                            webhook_signing_key=SecretStr(self.signing_key))  # fmt: skip
        self.app = create_app(settings, engine=self.api)
        # No lifespan: the background webhook loop must not race the test's own Deliverer.
        config = uvicorn.Config(self.app, host="127.0.0.1", port=0, log_level="warning",
                                lifespan="off")  # fmt: skip
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 20
        while not self.server.started:
            assert self.thread.is_alive(), "the API server stopped while starting"
            assert time.monotonic() < deadline, "the API server did not start"
            time.sleep(0.05)
        port = self.server.servers[0].sockets[0].getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        try:
            self._sign_up(owner)
        except BaseException:
            self.close()
            raise

    def _sign_up(self, owner: Engine) -> None:
        """A tenant, its administrator and an API key for the samples."""
        password = secrets.token_urlsafe(18)
        self.tenant = create_tenant(owner, "Acme", "admin", password)
        _, login = self.post("/v1/auth/login", {
            "tenant": str(self.tenant), "login": "admin", "password": password})  # fmt: skip
        self.admin = {"Authorization": f"Bearer {login['token']}"}
        status, key = self.post("/v1/api-keys", {
            "name": "Sample ERP", "scopes": ["fleet:read", "fleet:write"]}, self.admin)  # fmt: skip
        assert status == 201, key
        self.key = key["token"]

    def post(self, path: str, body: Any, headers: Mapping[str, str] | None = None) -> Any:
        """POST JSON to the live server; returns the status and the decoded answer."""
        headers = {"Content-Type": "application/json", **(headers or {})}
        data = json.dumps(body).encode()
        url = self.url + path  # http://127.0.0.1:<port>: the local test server
        request = urllib.request.Request(url, data=data, method="POST", headers=headers)  # noqa: S310
        try:
            with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def close(self) -> None:
        self.server.should_exit = True
        self.thread.join(10)
        assert not self.thread.is_alive(), "the API server did not stop"


@pytest.fixture(scope="module")
def live(engines: tuple[Engine, Engine]) -> Iterator[Live]:
    server = Live(engines)
    yield server
    server.close()


def check_client(summary: dict[str, Any]) -> None:
    assert summary["created"] == summary["retried"]  # the retry created nothing
    assert summary["replayed"] == "true"
    assert len(summary["listed"]) == 3  # read across pages of two
    assert summary["missing"] == "not_found"


@pytest.mark.req("IN-01")
def test_the_python_client_sample_runs_against_the_api(live: Live) -> None:
    summary = run([sys.executable, "-I", str(PYTHON_CLIENT)],
                  env={"TLO_API_URL": live.url, "TLO_API_KEY": live.key})  # fmt: skip
    check_client(summary)


@pytest.mark.req("IN-01")
def test_the_typescript_client_sample_runs_against_the_api(live: Live) -> None:
    summary = run([node(), str(TS_CLIENT)], env={"TLO_API_URL": live.url, "TLO_API_KEY": live.key})
    check_client(summary)


@pytest.fixture(scope="module")
def delivery(live: Live) -> dict[str, Any]:
    """A real signed delivery of the API, as a receiver gets it."""
    status, created = live.post("/v1/webhooks", {
        "label": "Sample receiver", "url": "https://hooks.example.com/tlo",
        "events": ["plan.ready"]}, live.admin)  # fmt: skip
    assert status == 201, created
    with tenant_session(live.api, live.tenant, "test") as session:
        emit(session, live.tenant, EventType.PLAN_READY, {"plan_id": "p-1", "status": "validated"})
    sent: list[tuple[dict[str, str], bytes]] = []

    def capture(target: Target, address: str, headers: Mapping[str, str], body: bytes,
                timeout_s: float) -> int:  # fmt: skip
        sent.append((dict(headers), body))
        return 204

    Deliverer(live.api, live.signing_key.encode(), timeout_s=5,
              resolver=lambda h, p: ["93.184.215.14"], transport=capture).run_once()  # fmt: skip
    ((headers, body),) = sent
    return {"secret": created["secret"], "header": headers["TLO-Signature"],
            "body": body.decode(), "now": time.time()}  # fmt: skip


def verifications(command: list[str], request: dict[str, Any]) -> list[bool]:
    """The verdicts of a verifier: genuine, changed body, other secret, replayed later, and
    two malformed headers (refused, not a crash)."""
    stamp = request["header"].split(",")[0]
    cases = [request, {**request, "body": request["body"].replace("p-1", "p-2")},
             {**request, "secret": request["secret"][:-1] + "x"},
             {**request, "now": request["now"] + 301},
             {**request, "header": "t=\u00b2,v1=" + "0" * 64},  # a digit that is not ASCII
             {**request, "header": stamp + ",v1=\u00e9" + "0" * 63}]  # fmt: skip
    return [run(command, stdin=json.dumps(case))["valid"] for case in cases]


@pytest.mark.req("IN-01")
@pytest.mark.req("SE-05")
def test_the_python_verifier_accepts_only_genuine_deliveries(delivery: dict[str, Any]) -> None:
    command = [sys.executable, "-I", str(PYTHON_VERIFIER)]
    assert verifications(command, delivery) == [True, False, False, False, False, False]


@pytest.mark.req("IN-01")
@pytest.mark.req("SE-05")
def test_the_typescript_verifier_accepts_only_genuine_deliveries(
    delivery: dict[str, Any],
) -> None:
    assert verifications([node(), str(TS_VERIFIER)], delivery) == [
        True,
        False,
        False,
        False,
        False,
        False,
    ]


def test_the_guide_includes_every_sample() -> None:
    guide = "".join(p.read_text("utf-8") for p in (ROOT / "docs" / "integration").glob("*.md"))
    for sample in (PYTHON_CLIENT, PYTHON_VERIFIER, TS_CLIENT, TS_VERIFIER):
        assert f"samples/{sample.parent.name}/{sample.name}" in guide, sample.name
