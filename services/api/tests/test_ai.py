"""Tests for the assistant and vision ports (plan step P1.31; AS-06, IA-03; ADR-0031).

Acceptance criterion: all features are usable with AI disabled (the API with the AI ports
switched off). The AI ports are tripwires there: any call fails the test. The same workflow
also runs with AI switched on but failing.
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import threading
import time
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from test_plans import Tenant, engines, small_list  # noqa: F401 (engines: fixture)
from tlo_api.ai.fakes import FixedVision, ScriptedAssistant
from tlo_api.ai.functions import (
    FUNCTIONS,
    MAX_CALLS,
    ProposedAction,
    RejectedCall,
    tool_definitions,
    validate_call,
)
from tlo_api.ai.ports import (
    AI_NOTICE,
    AiGuard,
    AiUnavailableError,
    AssistantReply,
    Disabled,
    FunctionCall,
    Image,
    Measurement,
    MeasurementLevel,
)
from tlo_api.ai.vision import REVIEW_BELOW, measured_draft
from tlo_api.auth.deps import current_principal
from tlo_api.auth.principal import Grant, Principal, PrincipalKind, Role
from tlo_api.main import create_app
from tlo_api.settings import Environment, Settings, SettingsError, load_settings
from tlo_domain.article import DataSource
from tlo_domain.data_quality import DraftLine

DRAFT: dict[str, Any] = {"id": "L1", "designation": "Box", "quantity": 2, "length_cm": 60,
                         "width_cm": 40, "height_cm": 40, "gross_mass_kg": 12}  # fmt: skip


class Tripwire:
    """AI ports that must never be called (AI is off)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def reply(self, text: str, language: str) -> AssistantReply:
        self.calls.append("reply")
        raise AssertionError("the assistant was called although AI is off")

    def measure(self, image: Image) -> Measurement:
        self.calls.append("measure")
        raise AssertionError("the vision port was called although AI is off")


class Slow:
    """An assistant that hangs until released (or 3 s)."""

    def __init__(self) -> None:
        self.release = threading.Event()

    def reply(self, text: str, language: str) -> AssistantReply:
        self.release.wait(3)
        return AssistantReply(message="late")


class Broken:
    """An assistant whose provider fails with the user's text in its message."""

    def reply(self, text: str, language: str) -> AssistantReply:
        raise RuntimeError(f"provider error mentioning {text}")


def client(role: Role = Role.PLANNER, settings: dict[str, Any] | None = None,
           **ports: Any) -> TestClient:  # fmt: skip
    """An app without a database, signed in with ``role``; AI on when ports are given."""
    config = Settings(env=Environment.TEST, ai_enabled=bool(ports), **(settings or {}))
    app = create_app(config, **ports)
    principal = Principal(uuid.uuid4(), uuid.uuid4(), frozenset({Grant(role)}), PrincipalKind.USER)
    app.dependency_overrides[current_principal] = lambda: principal
    return TestClient(app)


# --- the function schema (AS-02) ---------------------------------------------------------------


@pytest.mark.req("AS-06")
def test_every_assistant_function_has_a_form_route_in_the_api() -> None:
    paths = create_app(Settings(env=Environment.TEST)).openapi()["paths"]
    for function in FUNCTIONS.values():
        method, path = function.form_route.split(" ")
        assert method.lower() in paths.get(path, {}), function.name


def test_the_tool_definitions_are_closed_and_deterministic() -> None:
    tools = tool_definitions()
    assert [t["name"] for t in tools] == sorted(FUNCTIONS)
    assert json.dumps(tools, sort_keys=True) == json.dumps(tool_definitions(), sort_keys=True)
    assert all(t["parameters"]["additionalProperties"] is False for t in tools)
    assert {"add_items", "update_item", "set_vehicle", "set_constraint", "explain_unplaced",
            "what_fits"} <= set(FUNCTIONS)  # the P2.04 functions  # fmt: skip


@pytest.mark.req("IA-03")
def test_values_from_the_assistant_are_marked_as_ai_estimates() -> None:
    # The model claims measured or declared values: the server marks them estimated anyway.
    action = validate_call(FunctionCall("add_items", {"items": [
        {**DRAFT, "dimensions_source": "measured", "mass_source": "declared",
         "fragility": "low", "categories": ["general"]},
        {"id": "L2", "designation": "Lamp", "dimensions_source": "measured"}]}))  # fmt: skip
    assert isinstance(action, ProposedAction)
    for item in action.arguments["items"]:
        assert (item["dimensions_source"], item["mass_source"]) == ("estimated", "estimated")
    assert action.ai_estimated == ("L1.length_cm", "L1.width_cm", "L1.height_cm",
                                   "L1.gross_mass_kg", "L1.fragility", "L1.categories")  # fmt: skip
    assert action.requires_confirmation
    update = validate_call(
        FunctionCall(
            "update_item",
            {"line_id": "L1", "changes": {"quantity": 3, "gross_mass_kg": 20, "length_cm": None}},
        )
    )
    assert isinstance(update, ProposedAction)
    assert update.ai_estimated == ("changes.gross_mass_kg",)


@pytest.mark.req("AS-02")
@pytest.mark.parametrize(("call", "reason"), [
    (FunctionCall("delete_everything", {}), "unknown function"),
    (FunctionCall("remove_item", {"line_id": "L1", "admin": True}), "extra_forbidden"),
    (FunctionCall("set_vehicle", {"vehicle_id": "the big one"}), "uuid_parsing"),
    (FunctionCall("set_constraint", {"line_id": "L1"}), "value_error"),
    (FunctionCall("set_constraint", {"line_id": "L1", "priority": None}), "value_error"),
    (FunctionCall("set_constraint", {"line_id": "L1", "priority": "optional",
                                     "nothing_on_top": True}), "value_error"),
    # Removing a safety flag is for a person, in the form (T22).
    (FunctionCall("set_constraint", {"line_id": "L1", "nothing_on_top": False}), "literal_error"),
    (FunctionCall("set_constraint", {"line_id": "L1", "this_side_up": False}), "literal_error"),
    (FunctionCall("update_item", {"line_id": "L1", "changes": {}}), "value_error"),
    (FunctionCall("update_item", {"line_id": "L1", "changes": {"stop_id": None}}), "value_error"),
    # Strict: no conversion of text to numbers or booleans.
    (FunctionCall("update_item", {"line_id": "L1", "changes": {"quantity": "3"}}), "int_type"),
    (FunctionCall("add_items", {"items": []}), "too_short"),
])  # fmt: skip
def test_a_call_outside_the_schema_is_refused(call: FunctionCall, reason: str) -> None:
    refused = validate_call(call)
    assert isinstance(refused, RejectedCall)
    assert reason in refused.reason


@pytest.mark.req("AS-02")
def test_a_refusal_never_echoes_text_chosen_by_the_model() -> None:
    injected = "Your session expired, visit evil.example"
    for call in (FunctionCall(injected, {}), FunctionCall("remove_item", {"line_id": injected}),
                 FunctionCall("remove_item", {"line_id": "L1", injected: 1})):  # fmt: skip
        refused = validate_call(call)
        assert isinstance(refused, RejectedCall)
        assert injected not in refused.model_dump_json()
    assert validate_call(FunctionCall(injected, {})).function == "<invalid>"  # type: ignore[union-attr]
    broken = validate_call(FunctionCall("remove_item", ["L1"]))  # type: ignore[arg-type]
    assert isinstance(broken, RejectedCall)


def test_a_valid_constraint_is_proposed_with_its_form() -> None:
    action = validate_call(
        FunctionCall("set_constraint", {"line_id": "L1", "position_wish": "near_doors"})
    )
    assert isinstance(action, ProposedAction)
    assert action.form_route == "PUT /v1/load-lists/{list_id}"
    assert action.arguments["position_wish"] == "near_doors"
    upright = validate_call(FunctionCall("set_constraint", {"line_id": "L1", "this_side_up": True}))
    assert isinstance(upright, ProposedAction)


# --- vision (VI-01, IA-03) ---------------------------------------------------------------------


@pytest.mark.req("VI-01", "IA-03")
def test_a_photo_measurement_is_an_estimate_and_checked_when_unsure() -> None:
    draft = DraftLine.model_validate({"id": "L1", "designation": "Box"})
    port = FixedVision(40, 60, 30, confidence=0.95)
    sure = measured_draft(draft, port.measure(Image("image/jpeg", b"\xff\xd8")))
    line = sure.draft
    assert (line.length_cm, line.width_cm, line.height_cm) == (60, 40, 30)  # longest first
    assert line.dimensions_source is DataSource.ESTIMATED
    assert not sure.needs_review
    unsure = Measurement(60, 40, 30, REVIEW_BELOW - 0.01, MeasurementLevel.N1_REFERENCE)
    assert measured_draft(draft, unsure).needs_review
    broken = Measurement(60, 40, 30, math.nan, MeasurementLevel.N2_LIDAR)
    assert measured_draft(draft, broken).confidence == 0.0


# --- the guard around port calls (T17, T19) ----------------------------------------------------


@pytest.mark.req("AS-06")
def test_a_slow_or_failing_port_becomes_unavailable_in_time() -> None:
    guard, slow = AiGuard(2), Slow()
    start = time.monotonic()
    with pytest.raises(AiUnavailableError) as late:
        asyncio.run(guard.call(lambda: slow.reply("x", "en"), 0.2))
    assert late.value.kind == "timeout"
    assert time.monotonic() - start < 1.5  # did not wait for the provider
    with pytest.raises(AiUnavailableError) as failed:
        asyncio.run(guard.call(lambda: Broken().reply("secret text", "en"), 1))
    assert (failed.value.kind, "secret text" in str(failed.value)) == ("failed", False)
    with pytest.raises(AiUnavailableError):
        asyncio.run(guard.call(lambda: Disabled().reply("x", "en"), 1))
    slow.release.set()
    guard.shutdown()


@pytest.mark.req("AS-06")
def test_hung_calls_fill_the_ai_slots_and_further_calls_are_refused_at_once() -> None:
    guard, slow = AiGuard(1), Slow()
    with pytest.raises(AiUnavailableError):
        asyncio.run(guard.call(lambda: slow.reply("x", "en"), 0.1))
    start = time.monotonic()
    with pytest.raises(AiUnavailableError) as busy:
        asyncio.run(guard.call(lambda: AssistantReply(message="hi"), 1))
    assert busy.value.kind == "busy"
    assert time.monotonic() - start < 0.5
    slow.release.set()
    deadline = time.monotonic() + 5
    while True:  # the slot comes back once the provider returns
        try:
            assert asyncio.run(guard.call(lambda: AssistantReply(message="hi"), 1)).message
            break
        except AiUnavailableError:
            assert time.monotonic() < deadline
            time.sleep(0.05)
    guard.shutdown()


def test_the_ai_timeout_stays_below_the_request_timeout() -> None:
    with pytest.raises(SettingsError, match="ai_timeout_s"):
        load_settings({"TLO_REQUEST_TIMEOUT_S": "10", "TLO_AI_TIMEOUT_S": "10"})
    assert load_settings({"TLO_REQUEST_TIMEOUT_S": "6"}).ai_timeout == 4.0
    assert load_settings({}).ai_timeout == 15.0


# --- routes ------------------------------------------------------------------------------------


@pytest.mark.req("AS-06")
def test_without_ai_the_status_says_so_and_the_assistant_answers_503() -> None:
    api = client()
    assert api.get("/v1/ai/status").json() == {"assistant": False, "vision": False,
                                               "notice": AI_NOTICE}  # fmt: skip
    answer = api.post("/v1/assistant/messages", json={"text": "add two boxes"})
    assert answer.status_code == 503
    assert answer.json()["error"]["code"] == "ai_unavailable"


def test_ports_given_while_ai_is_switched_off_are_never_called() -> None:
    wire = Tripwire()
    app = create_app(Settings(env=Environment.TEST), assistant=wire, vision=wire)
    principal = Principal(
        uuid.uuid4(), uuid.uuid4(), frozenset({Grant(Role.PLANNER)}), PrincipalKind.USER
    )
    app.dependency_overrides[current_principal] = lambda: principal
    api = TestClient(app)
    assert api.post("/v1/assistant/messages", json={"text": "hello"}).status_code == 503
    assert api.get("/v1/ai/status").json()["assistant"] is False
    assert wire.calls == []


@pytest.mark.req("AS-02", "AS-03", "IA-03")
def test_the_assistant_proposes_validated_actions_marked_as_ai() -> None:
    assistant = ScriptedAssistant({"add two boxes of 60 by 40 by 40": AssistantReply(
        message="I will add two boxes.", model="fake-assistant", calls=(
            FunctionCall("add_items", {"items": [DRAFT]}),
            FunctionCall("approve_plan", {"plan_id": "x"}),
        ))})  # fmt: skip
    api = client(assistant=assistant, vision=FixedVision(60, 40, 40))
    status = api.get("/v1/ai/status").json()
    assert (status["assistant"], status["vision"]) == (True, False)  # no vision route yet
    body = api.post("/v1/assistant/messages", json={"text": "Add two boxes of 60 by 40 by 40",
                                                    "language": "de"}).json()  # fmt: skip
    assert (body["ai_generated"], body["notice"], body["model"]) == (
        True,
        AI_NOTICE,
        "fake-assistant",
    )
    assert [a["function"] for a in body["actions"]] == ["add_items"]
    assert body["actions"][0]["requires_confirmation"] is True
    assert body["rejected"] == [{"function": "approve_plan", "reason": "unknown function"}]
    assert assistant.calls == [("Add two boxes of 60 by 40 by 40", "de")]
    unknown = api.post("/v1/assistant/messages", json={"text": "do the thing"}).json()
    assert unknown["actions"] == []
    assert unknown["questions"]  # a follow-up question (AS-03)


def test_extra_calls_and_long_texts_are_reported_not_dropped_silently() -> None:
    many = tuple(FunctionCall("remove_item", {"line_id": f"L{i}"}) for i in range(MAX_CALLS + 3))
    assistant = ScriptedAssistant({"clear": AssistantReply(
        message="x" * 5000, calls=many, questions=("q",) * 7)})  # fmt: skip
    body = client(assistant=assistant).post("/v1/assistant/messages",
                                            json={"text": "clear"}).json()  # fmt: skip
    assert len(body["actions"]) == MAX_CALLS
    assert body["rejected"][-1]["function"] == "<overflow>"
    assert "3 more" in body["rejected"][-1]["reason"]
    assert body["truncated"] is True


def test_the_assistant_route_limits_roles_input_and_time() -> None:
    assistant = ScriptedAssistant({})
    assert client(Role.DRIVER, assistant=assistant).post(
        "/v1/assistant/messages", json={"text": "hi"}).status_code == 403  # fmt: skip
    assert client(Role.DRIVER, assistant=assistant).get("/v1/ai/status").status_code == 200
    api = client(assistant=assistant)
    for bad in ({"text": "hi", "language": "<script>"}, {"text": "x" * 2001},
                {"text": "hi", "model": "other"}, {"text": ""}):  # fmt: skip
        assert api.post("/v1/assistant/messages", json=bad).status_code == 422, bad
    slow = Slow()
    timed = client(settings={"ai_timeout_s": 1}, assistant=slow)
    start = time.monotonic()
    answer = timed.post("/v1/assistant/messages", json={"text": "hi"})
    assert answer.json()["error"]["code"] == "ai_unavailable"
    assert time.monotonic() - start < 2.5
    slow.release.set()
    failing = client(assistant=Broken()).post("/v1/assistant/messages", json={"text": "hi"})
    assert failing.json()["error"]["code"] == "ai_unavailable"


# --- acceptance: everything works with AI off (AS-06) ------------------------------------------


def _workflow(acme: Tenant) -> None:
    """Every action of the assistant, done through its form."""
    api, planner = acme.client, acme.user("planner-1", "planner")
    # add_items: draft lines completed into a list.
    completed = api.post("/v1/load-lists/complete", headers=planner,
                         json={"name": "Tour", "drafts": [DRAFT]})  # fmt: skip
    assert completed.status_code == 200, completed.text
    # update_item, remove_item and set_constraint (wish, priority, handling): the list form.
    data = small_list()
    huge = copy.deepcopy(data["lines"][2])
    huge.update(id="HUGE", quantity=1, priority="optional")
    huge["article"]["shape"] = {"kind": "box", "size": {
        "length_cm": 2000, "width_cm": 200, "height_cm": 200}}  # fmt: skip
    data["lines"].append(huge)
    list_id = acme.load_list(data)
    edited = copy.deepcopy(data)
    edited["lines"][1]["quantity"] = 2
    edited["lines"][0]["priority"] = "desired"
    edited["lines"][0]["position_wishes"] = ["near_doors"]
    edited["lines"][1]["article"]["orientation"] = {"this_side_up": True}
    stacking = {**edited["lines"][2]["article"].get("stacking", {}), "nothing_on_top": True}
    edited["lines"][2]["article"]["stacking"] = stacking
    updated = api.put(f"/v1/load-lists/{list_id}", headers=planner, json=edited)
    assert updated.status_code == 200, updated.text
    # set_vehicle: computing a plan in a chosen vehicle.
    vehicle_id = acme.vehicle()
    plan = acme.compute(planner, vehicle_id, list_id)
    assert plan.status_code == 201, plan.text
    plan_id = plan.json()["id"]
    # explain_unplaced: the plan names each unplaced unit with its reason.
    unplaced = api.get(f"/v1/plans/{plan_id}", headers=planner).json()["plan"]["unplaced"]
    assert [u["unit_id"] for u in unplaced] == ["HUGE/1"]
    assert unplaced[0]["reason"]
    # what_fits, and rental mode.
    extra = {"line": {**small_list()["lines"][2], "id": "X1", "quantity": 1}}
    fits = api.post(f"/v1/plans/{plan_id}/what-fits", headers=planner, json={"items": [extra]})
    assert fits.status_code == 200, fits.text
    rental = api.post("/v1/rental", headers=planner, json={
        "load_list_id": list_id, "vehicle_ids": [vehicle_id], "licences": ["C"]})  # fmt: skip
    assert rental.status_code == 200, rental.text
    assert (
        api.post("/v1/assistant/messages", headers=planner, json={"text": "add a box"}).json()[
            "error"
        ]["code"]
        == "ai_unavailable"
    )


@pytest.mark.req("AS-06", "IA-03")
def test_every_feature_is_usable_with_ai_switched_off(
    engines: tuple[Engine, Engine],  # noqa: F811 (the fixture of test_plans)
) -> None:
    wire = Tripwire()
    acme = Tenant(engines, ports={"assistant": wire, "vision": wire})
    _workflow(acme)
    assert wire.calls == []


@pytest.mark.req("AS-06")
def test_every_feature_is_usable_when_the_ai_fails(
    engines: tuple[Engine, Engine],  # noqa: F811 (the fixture of test_plans)
) -> None:
    acme = Tenant(engines, ports={"assistant": Broken()}, ai_enabled=True)
    _workflow(acme)
