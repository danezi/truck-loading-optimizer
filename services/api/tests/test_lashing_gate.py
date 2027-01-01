"""The API accepts the top-over lashing mode only in pilot deployments (P2.90, ADR-0079 §4).

The web app hides the switch in release builds; the API is the boundary. A deployment without
``TLO_LASHING_MODE=pilot`` refuses a list in the mode when it is stored, and a stored one when
a plan would be computed or changed with it.
"""

from __future__ import annotations

import ast
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from tlo_api.auth.deps import current_principal
from tlo_api.auth.principal import Grant, Principal, PrincipalKind, Role
from tlo_api.errors import ApiError
from tlo_api.main import create_app
from tlo_api.planning import Planner, require_lashing_mode
from tlo_api.settings import Environment, LashingMode, Settings, SettingsError, load_settings
from tlo_domain.load_list import LoadList

SRC = Path(__file__).resolve().parents[1] / "src" / "tlo_api"


def listing(mode: bool | None) -> dict[str, Any]:
    """A one-line list, with the lashing mode on, off or undeclared (``None``)."""
    data: dict[str, Any] = {
        "name": "l",
        "lines": [{
            "id": "a",
            "article": {
                "reference": "A", "designation": "Crate", "gross_mass_kg": 100,
                "shape": {"kind": "box",
                          "size": {"length_cm": 120, "width_cm": 80, "height_cm": 100}},
            },
        }],
    }  # fmt: skip
    if mode is not None:
        data["securing"] = {"top_over_lashing": mode}
    return data


def client(mode: LashingMode | None = None) -> TestClient:
    """An app without a database, signed in as a planner."""
    settings = Settings(env=Environment.TEST) if mode is None else Settings(
        env=Environment.TEST, lashing_mode=mode)  # fmt: skip
    app = create_app(settings)
    planner = Principal(
        uuid.uuid4(), uuid.uuid4(), frozenset({Grant(Role.PLANNER)}), PrincipalKind.USER
    )
    app.dependency_overrides[current_principal] = lambda: planner
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.req("AR-05")
def test_the_mode_is_off_unless_the_deployment_turns_it_on() -> None:
    assert Settings().lashing_mode is LashingMode.OFF
    assert load_settings({"TLO_LASHING_MODE": "pilot"}).lashing_mode is LashingMode.PILOT
    with pytest.raises(SettingsError, match="TLO_LASHING_MODE"):
        load_settings({"TLO_LASHING_MODE": "on"})


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-07")
def test_the_gate_refuses_only_a_list_in_the_mode() -> None:
    with pytest.raises(ApiError) as refused:
        require_lashing_mode(LoadList.model_validate(listing(True)), offered=False)
    assert refused.value.status == 422
    assert "top_over_lashing" in refused.value.message
    require_lashing_mode(LoadList.model_validate(listing(True)), offered=True)
    for mode in (False, None):
        require_lashing_mode(LoadList.model_validate(listing(mode)), offered=False)


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-07")
@pytest.mark.parametrize("method", ["post", "put"])
def test_storing_a_list_in_the_mode_is_refused_outside_pilots(method: str) -> None:
    path = "/v1/load-lists" if method == "post" else f"/v1/load-lists/{uuid.uuid4()}"
    refused = getattr(client(), method)(path, json=listing(True))
    assert refused.status_code == 422
    assert "lashing mode" in refused.json()["error"]["message"]
    # Turning the mode off is always accepted: the request goes on to the (absent) database.
    assert getattr(client(), method)(path, json=listing(False)).status_code != 422
    # A pilot deployment accepts it.
    piloted = getattr(client(LashingMode.PILOT), method)(path, json=listing(True))
    assert piloted.status_code != 422


def _calls_gate(function: ast.AsyncFunctionDef | ast.FunctionDef) -> bool:
    return any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
               and node.func.id == "require_lashing_mode"
               for node in ast.walk(function))  # fmt: skip


def _routed(function: ast.AsyncFunctionDef | ast.FunctionDef) -> bool:
    """A route that may change data: any decorator ``<router>.post|put|patch|api_route(...)``."""
    return any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
               and d.func.attr in {"post", "put", "patch", "api_route"}
               for d in function.decorator_list)  # fmt: skip


def _plans_or_stores(function: ast.AsyncFunctionDef | ast.FunctionDef) -> bool:
    """Calls a planner method (however the planner is reached) or stores a load list."""
    methods = {name for name in vars(Planner) if not name.startswith("_")}
    for node in ast.walk(function):
        if isinstance(node, ast.Attribute) and node.attr in {"add_load_list", "update_load_list",
                                                                "planner"}:  # fmt: skip
            return True
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in {"_planner", "validated_with"}:
                return True
            if isinstance(func, ast.Attribute) and func.attr in methods and (
                    "planner" in ast.unparse(func.value)):  # fmt: skip
                return True
    return False


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-07")
def test_every_endpoint_that_plans_or_stores_a_list_checks_the_mode() -> None:
    """A new planning or storing route cannot forget the gate (the web app is no boundary).

    Every module of the API is read, and every function in it (routes made inside a factory
    too): a route that changes data and plans or stores a list must call the gate.
    """
    missing, seen = [], []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in ast.walk(tree):
            if not isinstance(function, ast.AsyncFunctionDef | ast.FunctionDef):
                continue
            if _routed(function) and _plans_or_stores(function):
                name = f"{path.relative_to(SRC).as_posix()}:{function.name}"
                seen.append(name)
                if not _calls_gate(function):
                    missing.append(name)
    assert missing == []
    # The test still finds what it guards: the known planning and storing routes.
    assert {"load_lists.py:create_list", "load_lists.py:replace_list", "plans.py:compute",
            "plans.py:recompute_plan", "plans.py:add", "plans.py:rental", "splits.py:split",
            "variants.py:variants"} <= set(seen)  # fmt: skip


# --- with a database: what a deployment that turns the mode off does with stored data ----------


@pytest.fixture(scope="module")
def engines() -> Iterator[tuple[Any, Any]]:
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


@pytest.mark.req("AR-05")
@pytest.mark.req("AR-07")
def test_a_deployment_that_turns_the_mode_off_refuses_what_was_stored_with_it(
    engines: tuple[Any, Any],
) -> None:
    from test_plans import Tenant, small_list

    api = engines[1]
    pilot = Tenant(engines, lashing_mode=LashingMode.PILOT)
    planner = pilot.user("planner-1", "planner")
    vehicle = pilot.vehicle()
    list_id = pilot.load_list({**small_list(), "securing": {"top_over_lashing": True}})
    created = pilot.compute(planner, vehicle, list_id)
    assert created.status_code == 201, created.text
    plan_id = created.json()["id"]
    assert created.json()["status"] == "validated"
    # The same database, served by a deployment with the mode off (the default).
    off = TestClient(create_app(Settings(env=Environment.TEST, login_rate_per_min=1000),
                                engine=api), raise_server_exceptions=False)  # fmt: skip
    # Computing or changing a plan from the list in the mode is refused.
    refused = off.post("/v1/plans", headers=planner, json={
        "name": "Again", "vehicle_id": vehicle, "load_list_id": list_id})  # fmt: skip
    assert refused.status_code == 422
    assert refused.json()["error"]["details"][0]["path"] == "securing.top_over_lashing"
    item = {"item": {"line": {**small_list()["lines"][2], "id": "X1", "quantity": 1}}}
    assert off.post(f"/v1/plans/{plan_id}/suggestions", headers=planner,
                    json=item).status_code == 422  # fmt: skip
    assert off.post(f"/v1/plans/{plan_id}/recompute", headers=planner,
                    json={}).status_code == 422  # fmt: skip
    # The stored plan is refused on every read: never shown as valid, printed or filled.
    read = off.get(f"/v1/plans/{plan_id}", headers=planner).json()
    assert (read["status"], read["outdated"]) == ("refused", True)
    assert off.get(f"/v1/plans/{plan_id}/document.pdf", headers=planner).status_code == 409
    assert off.get(f"/v1/plans/{plan_id}/free-spaces", headers=planner).status_code == 409
    # The pilot deployment still serves it; with the mode turned off the list plans again.
    assert pilot.client.get(f"/v1/plans/{plan_id}", headers=planner).json()["status"] == (
        "validated")  # fmt: skip
    unstrapped = {**small_list(), "securing": {"top_over_lashing": False}}
    turned_off = off.put(f"/v1/load-lists/{list_id}", headers=planner, json=unstrapped)
    assert turned_off.status_code == 200, turned_off.text
    assert (
        off.post(
            "/v1/plans",
            headers=planner,
            json={"name": "Again", "vehicle_id": vehicle, "load_list_id": list_id},
        ).status_code
        == 201
    )
