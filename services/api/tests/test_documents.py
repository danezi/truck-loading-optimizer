"""Tests for the PDF load plan (plan step P1.32; DO-01, SI-03, DO-03, AR-07).

Acceptance criteria: the PDF lists every placed unit in loading order with its position and
orientation; estimated values and the decision-support notice are visible. The text of the
reference scenario's PDF is a golden file: accept a deliberate change with
``UPDATE_GOLDEN=1 uv run pytest services/api/tests/test_documents.py``.
"""

from __future__ import annotations

import copy
import dataclasses
import io
import json
import os
import re
import string
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader
from sqlalchemy import Engine
from tlo_api.documents.content import NotDocumentableError, plan_document
from tlo_api.documents.pdf import render_pdf
from tlo_api.documents.texts import TEXTS, Language
from tlo_api.errors import ApiError
from tlo_api.planning import Checked, Jobs, PlanStatus, check
from tlo_domain.plan import DECISION_SUPPORT_NOTICE, LoadPlan
from tlo_domain.vehicle import TareSource

ROOT = Path(__file__).resolve().parents[3]
GOLDEN = Path(__file__).parent / "golden" / "truck-7t5-mixed-en.txt"
sys.path.insert(0, str(ROOT / "tools" / "scenarios"))
import golden  # noqa: E402


def reference_data() -> dict[str, Any]:
    """The reference truck scenario as JSON data."""
    data: dict[str, Any] = json.loads(
        (golden.SCENARIO_DIR / "truck-7t5-mixed.json").read_text("utf-8"))  # fmt: skip
    return data


def planned(data: dict[str, Any]) -> Checked:
    """A scenario's data, planned and checked."""
    scenario = _scenario(data)
    return check(golden.run(scenario), scenario.rules)


@cache
def reference(estimated: bool = False) -> Checked:
    """The reference truck scenario, planned and checked (optionally with estimated data)."""
    data = reference_data()
    if estimated:
        article = data["load_list"]["lines"][0]["article"]
        article.update(mass_source="estimated", dimensions_source="estimated")
    return planned(data)


@cache
def stacked() -> Checked:
    """The reference scenario in a body 240 cm wide: rows of cartons and crates fill the width.

    Then every row is held by the side walls and the units are stacked (AR-04: a stack stands
    only where it is held, ADR-0017 amendment); in 245 cm a 5 cm gap is left at one wall.
    """
    data = reference_data()
    data["vehicle"]["interior"]["width_cm"] = 240
    for opening in data["vehicle"].get("openings", []):
        opening["width_cm"] = min(opening["width_cm"], 240)
    return planned(data)


def _scenario(data: dict[str, Any]) -> golden.Scenario:
    """A scenario from its JSON data (``golden.load_scenario`` reads only unchanged files)."""
    from tlo_domain.load_list import LoadList
    from tlo_domain.rules import strictest
    from tlo_domain.vehicle import Vehicle
    from tlo_engine import EngineParameters

    sets = golden.load_default_rule_sets()
    return golden.Scenario(
        name=data["name"], description=data["description"], seed=data["seed"],
        parameters=EngineParameters(**data.get("parameters", {})),
        rules=strictest([sets[k] for k in data["rule_sets"]]),
        vehicle=Vehicle.model_validate(data["vehicle"]), tractor=None,
        load_list=LoadList.model_validate(data["load_list"]),
    )  # fmt: skip


def pdf_text(data: bytes) -> list[str]:
    """The text of every page, as a PDF reader extracts it."""
    return [page.extract_text() for page in PdfReader(io.BytesIO(data)).pages]


def rows(text: str) -> dict[str, str]:
    """The steps table: the text of each row, keyed by ``"<rank> <unit>"``, in reading order."""
    starts = list(re.finditer(r"^(\d+) (\S+) ", text, flags=re.MULTILINE))
    return {f"{m[1]} {m[2]}": text[m.start():n.start() if n else len(text)]
            for m, n in zip(starts, [*starts[1:], None], strict=True)}  # fmt: skip


def _number(value: float) -> str:
    return f"{value:.0f}" if value == int(value) else f"{value:.1f}"


# --- content and rendering ---------------------------------------------------------------------


@pytest.mark.req("DO-01", "SI-03", "AR-07", "DO-03")
def test_the_reference_plan_prints_as_the_accepted_golden_text() -> None:
    # Ends with a newline, as the end-of-file hook keeps text files.
    text = "\n".join(pdf_text(render_pdf(plan_document(reference())))) + "\n"
    if os.environ.get("UPDATE_GOLDEN") == "1":
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(text, encoding="utf-8", newline="\n")
    assert text == GOLDEN.read_text(encoding="utf-8"), "accept a change with UPDATE_GOLDEN=1"


@pytest.mark.req("DO-01", "QL-03")
@pytest.mark.parametrize("language", list(Language))
def test_the_same_plan_always_gives_the_same_pdf_bytes(language: Language) -> None:
    first = render_pdf(plan_document(reference(), language))
    assert first.startswith(b"%PDF-")
    assert render_pdf(plan_document(reference(), language)) == first


@pytest.mark.req("DO-01", "SI-03")
@pytest.mark.parametrize("language", list(Language))
def test_every_placed_unit_is_listed_in_loading_order_with_position_and_orientation(
    language: Language,
) -> None:
    checked = reference()
    plan, texts = checked.plan, TEXTS[language]
    found = rows("\n".join(pdf_text(render_pdf(plan_document(checked, language)))))
    sequence = plan.loading_sequence()
    keys = [f"{p.loading_rank} {p.unit_id}" for p in sequence]
    listed = [k for k in found if k in set(keys)]
    assert listed == keys  # each placed unit once, in loading order
    assert [p.loading_rank for p in sequence] == list(range(1, len(sequence) + 1))
    for placement, key in zip(sequence, keys, strict=True):
        row = found[key].replace("\n", " ")
        x, y, z = (_number(v) for v in placement.position.as_tuple())
        assert f"{x} / {y} / {z}" in row, row
        assert f"({placement.rotation.value})" in row, row
        assert texts[placement.rotation.height_axis.value] in row, row


@pytest.mark.req("SI-03")
def test_a_unit_on_top_names_the_steps_it_rests_on() -> None:
    doc = plan_document(stacked())
    boxes = {b.rank: b for b in doc.boxes}
    on_top = [s for s in doc.steps if s.position[2] > 0]
    assert on_top
    for step in on_top:
        assert step.support.startswith("step "), step
        box = boxes[step.rank]
        for rank in (int(r) for r in step.support.removeprefix("step ").split(",")):
            below = boxes[rank]
            assert rank < step.rank  # loaded before
            assert below.high[2] == pytest.approx(box.low[2], abs=1e-4)  # its top, this bottom
            for axis in (0, 1):  # footprints overlap
                assert min(box.high[axis], below.high[axis]) > max(box.low[axis], below.low[axis])
    assert all(s.support == "floor" for s in doc.steps if s.position[2] == 0)


@pytest.mark.req("AR-07", "DM-02")
@pytest.mark.parametrize("language", list(Language))
def test_estimated_values_and_the_notice_are_visible_on_the_pdf(language: Language) -> None:
    checked = reference(estimated=True)
    texts = TEXTS[language]
    estimated = {u for v in checked.plan.violations if v.code.value == "estimated_data"
                 for u in v.unit_ids}  # fmt: skip
    assert estimated
    pages = pdf_text(render_pdf(plan_document(checked, language)))
    flat = [page.replace("\n", " ") for page in pages]
    notice = texts["notice"]
    assert all(notice in page for page in flat)  # on every page (AR-07)
    found = rows("\n".join(pages))
    marked = {k.split(" ", 1)[1] for k, row in found.items()
              if texts["estimated"] in row.replace("\n", " ")}  # fmt: skip
    placed = {p.unit_id for p in checked.plan.placements}
    assert marked == estimated & placed
    doc = plan_document(checked, language)
    assert all(u.mandatory for u in doc.unloaded)  # the reference leaves mandatory units out
    assert doc.errors
    first = flat[0]
    assert all(e in first for e in doc.errors)  # why it is incomplete, on the first page
    all_text = " ".join(flat)
    assert texts["flags"] in all_text
    assert texts["flags.none"] not in all_text
    assert "estimated" in all_text  # the flag message itself (the plan's own text)


@pytest.mark.req("AR-07")
def test_the_english_notice_is_the_domain_notice() -> None:
    assert TEXTS[Language.EN]["notice"] == DECISION_SUPPORT_NOTICE


@pytest.mark.req("DO-03")
def test_securing_hints_are_translated_and_the_strap_count_stays_indicative() -> None:
    checked = reference()
    assert checked.hints
    for language in Language:
        doc = plan_document(checked, language)
        assert len(doc.securing) == len(checked.hints)
        text = " ".join(pdf_text(render_pdf(doc))).replace("\n", " ")
        assert TEXTS[language]["securing.straps"] in text
    # The validator's void findings are not repeated under the warnings: they are the hints.
    assert not [f for f in plan_document(checked).findings if f.startswith("void: a ")]


def test_every_language_has_the_same_texts_and_placeholders() -> None:
    def fields(text: str) -> set[str]:
        return {f for _, f, _, _ in string.Formatter().parse(text) if f}

    english = TEXTS[Language.EN]
    for language in Language:
        assert TEXTS[language].keys() == english.keys(), language
        for key, text in TEXTS[language].items():
            assert fields(text) == fields(english[key]), (language, key)
            assert text.encode("cp1252", errors="strict")  # the PDF font's character set


@pytest.mark.req("OP-07", "AR-07")
def test_a_refused_plan_is_never_printed() -> None:
    checked = reference()
    first, second, *rest = checked.plan.loading_sequence()
    moved = second.model_copy(update={"position": first.position})
    broken: LoadPlan = checked.plan.model_copy(update={"placements": (first, moved, *rest)})
    refused = check(broken, golden.load_scenario(
        golden.SCENARIO_DIR / "truck-7t5-mixed.json").rules)  # fmt: skip
    assert refused.status is PlanStatus.REFUSED
    with pytest.raises(NotDocumentableError):
        plan_document(refused)


@pytest.mark.req("CA-06", "AR-07")
def test_an_incomplete_plan_says_so_and_a_validated_one_says_validated() -> None:
    checked = reference()
    assert checked.status is PlanStatus.INCOMPLETE
    texts = TEXTS[Language.EN]
    incomplete = pdf_text(render_pdf(plan_document(checked)))[0]
    assert texts["status.incomplete"] in incomplete
    validated = dataclasses.replace(checked, status=PlanStatus.VALIDATED)
    first = pdf_text(render_pdf(plan_document(validated)))[0]
    assert f"{texts['status']}: {texts['status.validated']}" in first
    assert texts["status.incomplete"] not in first


def test_characters_outside_the_font_are_replaced_not_dropped() -> None:
    checked = reference()
    named = dataclasses.replace(checked, plan=checked.plan.model_copy(
        update={"name": "Tour <Łódź> & Köln 東京"}))  # fmt: skip
    first = pdf_text(render_pdf(plan_document(named)))[0]
    assert "Tour <?ód?> & Köln ??" in first


@pytest.mark.req("DO-01")
def test_user_text_is_printed_as_text_never_as_markup() -> None:
    attack = '<img src="file:///etc/passwd"/><a href="javascript:x">x</a><font color="red">&nbsp;'
    data = reference_data()
    data["name"] = attack[:120]
    data["load_list"]["lines"][2]["article"]["designation"] = attack[:120]
    pdf = render_pdf(plan_document(planned(data)))
    text = " ".join(pdf_text(pdf)).replace("\n", " ")
    assert '<img src="file:///etc/passwd"/>' in text
    assert "&nbsp;" in text
    reader = PdfReader(io.BytesIO(pdf))
    for page in reader.pages:
        assert "/Annots" not in page  # no link
        resources = page.get("/Resources") or {}
        assert "/XObject" not in resources  # no image
    assert b"/URI" not in pdf


@pytest.mark.req("DO-01")
def test_the_longest_allowed_texts_still_fit_on_the_pages() -> None:
    data = reference_data()
    for index, line in enumerate(data["load_list"]["lines"]):
        line["id"] = f"{index}" + "L" * 63
        line["article"]["designation"] = "Designation " * 9 + "X" * 12  # 120 characters
    checked = planned(data)
    pages = pdf_text(render_pdf(plan_document(checked)))
    squeezed = "".join("".join(pages).split())  # long ids wrap inside their cells
    assert all(p.unit_id in squeezed for p in checked.plan.placements)


# --- background rendering ----------------------------------------------------------------------


def test_a_document_not_ready_in_time_is_forgotten_when_it_ends() -> None:
    import asyncio

    jobs = Jobs(workers=1, max_pending=4)
    release = threading.Event()
    tenant, owner = uuid.uuid4(), uuid.uuid4()
    job_id, result = asyncio.run(jobs.run(tenant, owner, release.wait, 0.01, keep=False))
    assert result is None
    release.set()
    deadline = time.monotonic() + 10
    while jobs.state(tenant, owner, job_id) is not None:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    jobs.shutdown()


def test_a_request_that_leaves_keeps_its_job_counted_until_it_ends() -> None:
    import asyncio

    jobs = Jobs(workers=1, max_pending=4)  # one job per tenant
    release = threading.Event()
    tenant, owner = uuid.uuid4(), uuid.uuid4()

    async def leave() -> None:
        task = asyncio.ensure_future(jobs.run(tenant, owner, release.wait, 60))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(leave())
    with pytest.raises(ApiError):  # the abandoned job still holds the tenant's place
        jobs.submit(tenant, owner, lambda: None)
    release.set()
    deadline = time.monotonic() + 10
    while True:
        try:
            jobs.submit(tenant, owner, lambda: None)
            break
        except ApiError:
            assert time.monotonic() < deadline
            time.sleep(0.01)
    jobs.shutdown()


# --- API ---------------------------------------------------------------------------------------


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


def _tenant(engines: tuple[Engine, Engine], **settings: Any) -> Any:
    from test_plans import Tenant

    return Tenant(engines, **settings)


def _small_list() -> dict[str, Any]:
    from test_plans import small_list

    return copy.deepcopy(small_list())


@pytest.mark.req("DO-01", "AR-07", "SE-02")
def test_the_api_prints_a_plan_for_its_readers_only(engines: tuple[Engine, Engine]) -> None:
    acme = _tenant(engines)
    planner = acme.user("planner-1", "planner")
    plan = acme.compute(planner, acme.vehicle(), acme.load_list(_small_list())).json()
    url = f"/v1/plans/{plan['id']}/document.pdf"
    answer = acme.client.get(url, headers=planner)
    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"] == "application/pdf"
    assert answer.headers["content-disposition"] == (
        f'attachment; filename="load-plan-{plan["id"]}.pdf"')  # fmt: skip
    assert answer.headers.get_list("cache-control") == ["no-store"]
    english = " ".join(pdf_text(answer.content)).replace("\n", " ")
    assert DECISION_SUPPORT_NOTICE in english
    assert acme.client.get(url, headers=planner).content == answer.content
    driver = acme.user("driver-1", "driver")
    german = acme.client.get(url, headers=driver, params={"language": "de"})
    assert german.status_code == 200
    assert TEXTS[Language.DE]["notice"] in " ".join(pdf_text(german.content)).replace("\n", " ")
    assert acme.client.get(url, headers=planner, params={"language": "xx"}).status_code == 422
    assert acme.client.get(url).status_code == 401
    other = _tenant(engines)
    stranger = other.user("planner-1", "planner")
    assert other.client.get(url, headers=stranger).status_code == 404
    unknown = f"/v1/plans/{uuid.uuid4()}/document.pdf"
    assert acme.client.get(unknown, headers=planner).status_code == 404


@pytest.mark.req("SE-02", "SE-05")
def test_a_reader_of_another_site_cannot_print_a_plan(engines: tuple[Engine, Engine]) -> None:
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    owner_engine, _ = engines
    acme = _tenant(engines)
    site_a, site_b = uuid.uuid4(), uuid.uuid4()
    with Session(owner_engine) as session, session.begin():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(acme.id)})
        for site, name in ((site_a, "A"), (site_b, "B")):
            session.execute(text("INSERT INTO sites (id, tenant_id, name) VALUES (:s, :t, :n)"),
                            {"s": site, "t": acme.id, "n": name})  # fmt: skip
    from test_plans import VEHICLE

    vehicle = acme.client.post("/v1/vehicles", headers=acme.admin, json={
        "vehicle": {**copy.deepcopy(VEHICLE), "name": "On A"}, "site_id": str(site_a)})  # fmt: skip
    assert vehicle.status_code == 201, vehicle.text
    plan = acme.compute(acme.admin, vehicle.json()["id"], acme.load_list(_small_list())).json()
    url = f"/v1/plans/{plan['id']}/document.pdf"
    for login, site in (("driver-a", site_a), ("driver-b", site_b)):
        acme.client.post("/v1/users", headers=acme.admin, json={
            "login": login, "password": acme.password,
            "roles": [{"role": "driver", "site_id": str(site)}]})  # fmt: skip
    assert acme.client.get(url, headers=acme.sign_in("driver-a")).status_code == 200
    assert acme.client.get(url, headers=acme.sign_in("driver-b")).status_code == 404


@pytest.mark.req("OP-07", "AR-07")
def test_the_api_never_prints_a_plan_changed_behind_its_back(
    engines: tuple[Engine, Engine],
) -> None:
    from sqlalchemy import text
    from tlo_api.db.session import tenant_session

    acme = _tenant(engines)
    planner = acme.user("planner-1", "planner")
    plan = acme.compute(planner, acme.vehicle(), acme.load_list(_small_list())).json()
    with tenant_session(engines[1], acme.id, "test") as session:
        session.execute(text(
            "UPDATE plans SET data = jsonb_set(data, '{placements,1,position}', "
            "data->'placements'->0->'position') WHERE id = :id"), {"id": plan["id"]})  # fmt: skip
    answer = acme.client.get(f"/v1/plans/{plan['id']}/document.pdf", headers=planner)
    assert answer.status_code == 409
    assert answer.headers["content-type"].startswith("application/json")


@pytest.mark.req("OP-07", "AR-07")
def test_the_api_never_prints_a_refused_plan_or_one_with_an_outdated_status(
    engines: tuple[Engine, Engine],
) -> None:
    from sqlalchemy import text
    from test_plans import FaultyPlanner
    from tlo_api.db.session import tenant_session

    faulty = _tenant(engines, planner=FaultyPlanner())
    planner = faulty.user("planner-1", "planner")
    refused = faulty.compute(planner, faulty.vehicle(), faulty.load_list(_small_list())).json()
    assert refused["status"] == "refused"
    answer = faulty.client.get(f"/v1/plans/{refused['id']}/document.pdf", headers=planner)
    assert answer.status_code == 409
    assert "refused" in answer.json()["error"]["message"]
    acme = _tenant(engines)
    planner = acme.user("planner-1", "planner")
    plan = acme.compute(planner, acme.vehicle(), acme.load_list(_small_list())).json()
    assert plan["status"] == "validated"
    with tenant_session(engines[1], acme.id, "test") as session:
        session.execute(text("UPDATE plans SET status = 'incomplete' WHERE id = :id"),
                        {"id": plan["id"]})  # fmt: skip
    stale = acme.client.get(f"/v1/plans/{plan['id']}/document.pdf", headers=planner)
    assert stale.status_code == 409
    assert "out of date" in stale.json()["error"]["message"]


def test_a_document_not_ready_in_time_answers_503_with_retry_after(
    engines: tuple[Engine, Engine],
) -> None:
    acme = _tenant(engines)
    planner = acme.user("planner-1", "planner")
    plan = acme.compute(planner, acme.vehicle(), acme.load_list(_small_list())).json()
    answer = acme.client.get(f"/v1/plans/{plan['id']}/document.pdf", headers=planner)
    assert answer.status_code == 200
    acme.client.app.state.plan_wait_s = 0  # the next document is never ready in time
    late = acme.client.get(f"/v1/plans/{plan['id']}/document.pdf", headers=planner)
    assert late.status_code == 503
    assert late.headers["retry-after"] == "5"


# --- load distribution plan (P1.33) ------------------------------------------------------------


def scenario_data(name: str) -> dict[str, Any]:
    """A golden scenario as JSON data."""
    data: dict[str, Any] = json.loads((golden.SCENARIO_DIR / f"{name}.json").read_text("utf-8"))
    return data


@pytest.mark.req("DO-02", "RE-01")
@pytest.mark.parametrize("language", list(Language))
def test_the_pdf_draws_the_load_distribution_plan_with_the_load_inside(language: Language
                                                                       ) -> None:  # fmt: skip
    checked = reference()
    doc = plan_document(checked, language)
    dist, texts = doc.distribution, TEXTS[language]
    assert dist.reason is None
    assert dist.points[0].x_cm == 0.0
    assert dist.points[-1].x_cm == checked.plan.vehicle.interior.length_cm
    assert [s.label for s in dist.states] == [texts["state.full"]]
    assert all(s.inside for s in dist.states)
    # Spans cover the cargo space in order and say what limits the payload.
    assert dist.limits[0].start_cm == 0.0
    assert dist.limits[-1].end_cm == dist.length_cm
    assert {span.limit for span in dist.limits} <= {v for k, v in texts.items()
                                                    if k.startswith("limit.")}  # fmt: skip
    text = "\n".join(pdf_text(render_pdf(doc)))
    for key in ("distribution", "distribution.x", "state.full", "state.inside", "limits"):
        assert texts[key] in text, key
    assert texts["state.outside"] not in text


@pytest.mark.req("DO-02", "RE-01")
def test_the_states_after_each_stop_are_drawn_and_named_by_their_stop() -> None:
    checked = planned(scenario_data("multi-stop"))
    assert checked.status is not PlanStatus.REFUSED
    doc = plan_document(checked)
    states = doc.distribution.states
    stops = sorted(checked.plan.load_list.stops, key=lambda s: s.sequence)
    assert len(states) > 1
    assert states[0].label == "full load"
    assert all(s.label.startswith("after stop ") for s in states[1:])
    assert [s.number for s in states] == list(range(1, len(states) + 1))
    assert any(str(stop.sequence) in states[1].label for stop in stops)


@pytest.mark.req("DO-02", "RE-01")
@pytest.mark.parametrize("language", list(Language))
def test_a_load_outside_the_admissible_area_is_flagged(language: Language) -> None:
    # The same load on a vehicle with a smaller payload: its centre of gravity lies outside.
    checked = reference()
    vehicle = checked.plan.vehicle
    weights = vehicle.weights.model_copy(update={"payload_kg": 1000.0})
    plan = checked.plan.model_copy(
        update={"vehicle": vehicle.model_copy(update={"weights": weights})})  # fmt: skip
    doc = plan_document(dataclasses.replace(checked, plan=plan), language)
    state = doc.distribution.states[0]
    assert state.mass_kg > 1000.0
    assert not state.inside
    assert state.admissible.endswith(" - 1000 kg")
    text = "\n".join(pdf_text(render_pdf(doc)))
    assert TEXTS[language]["state.outside"] in text
    assert "1 !" in text  # the mark in the diagram, not only its colour


@pytest.mark.req("DO-02", "DM-03")
def test_a_plan_without_its_rule_set_says_why_there_is_no_distribution_plan() -> None:
    doc = plan_document(dataclasses.replace(reference(), rules=None))
    assert doc.distribution.reason == "the plan was checked without its rule set"
    assert doc.distribution.points == ()
    text = "\n".join(pdf_text(render_pdf(doc)))
    assert "The load distribution plan cannot be drawn: the plan was checked without" in text


@pytest.mark.req("DO-02", "DM-03")
def test_a_vehicle_the_model_cannot_compute_gives_the_reason_in_the_document() -> None:
    checked = reference()
    vehicle = checked.plan.vehicle
    supports = (*vehicle.supports, vehicle.supports[-1].model_copy(
        update={"label": "tag", "x_cm": vehicle.supports[-1].x_cm + 100}))  # fmt: skip
    plan = checked.plan.model_copy(
        update={"vehicle": vehicle.model_copy(update={"supports": supports})})  # fmt: skip
    doc = plan_document(dataclasses.replace(checked, plan=plan))
    assert doc.distribution.reason is not None
    assert "statically indeterminate" in doc.distribution.reason
    assert doc.distribution.states == ()


@pytest.mark.req("DO-02")
def test_the_minimum_payload_line_is_explained_when_the_vehicle_needs_load() -> None:
    checked = reference()
    vehicle = checked.plan.vehicle
    rear = vehicle.supports[-1]
    needy = rear.model_copy(update={"min_load_kg": (rear.tare_load_kg or 0.0) + 300.0})
    plan = checked.plan.model_copy(update={"vehicle": vehicle.model_copy(
        update={"supports": (*vehicle.supports[:-1], needy)})})  # fmt: skip
    doc = plan_document(dataclasses.replace(checked, plan=plan))
    assert any((p.min_kg or 0.0) > 0 for p in doc.distribution.points)
    text = "\n".join(pdf_text(render_pdf(doc)))
    assert TEXTS[Language.EN]["distribution.min"][:40] in text


@pytest.mark.req("DO-02", "DM-02", "RE-04")
def test_the_caveats_and_the_data_used_are_printed_next_to_the_plan() -> None:
    checked = reference(estimated=True)
    vehicle = checked.plan.vehicle
    rear = vehicle.supports[-1].model_copy(update={"liftable": True})
    weights = vehicle.weights.model_copy(update={"tare_source": TareSource.ESTIMATED})
    plan = checked.plan.model_copy(update={"vehicle": vehicle.model_copy(
        update={"supports": (*vehicle.supports[:-1], rear), "weights": weights})})  # fmt: skip
    doc = plan_document(dataclasses.replace(checked, plan=plan), Language.DE)
    texts = TEXTS[Language.DE]
    assert doc.distribution.caveats == (texts["caveat.liftable"], texts["caveat.tare"])
    assert [row[0] for row in doc.distribution.data] == [s.label for s in vehicle.supports]
    assert doc.distribution.states[0].label.endswith(texts["state.estimated"])
    assert "EU-96-53@" in doc.distribution.weights
    text = "\n".join(pdf_text(render_pdf(doc))).replace("\n", " ")
    for key in ("caveat.liftable", "distribution.data", "col.bearing"):
        assert texts[key][:30] in text, key


@pytest.mark.req("DO-02", "FL-03")
def test_a_centre_axle_trailer_says_its_diagram_is_stricter_than_the_check() -> None:
    from tlo_domain.vehicle import Vehicle

    checked = reference()
    trailer = Vehicle.model_validate({
        "name": "Centre-axle", "kind": "centre_axle_trailer", "body_type": "box",
        "interior": {"length_cm": 610, "width_cm": 245, "height_cm": 250},
        "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 250}],
        "weights": {"gross_vehicle_weight_kg": 10000, "tare_kg": 2500, "payload_kg": 7500},
        "supports": [{"label": "coupling", "kind": "drawbar_coupling", "x_cm": -150,
                      "max_load_kg": 1000, "tare_load_kg": 100},
                     {"label": "axle", "kind": "axle_group", "x_cm": 300, "max_load_kg": 10000,
                      "tare_load_kg": 2400, "axle_count": 2, "axle_spacing_cm": 135}],
    })  # fmt: skip
    plan = checked.plan.model_copy(update={"vehicle": trailer})
    doc = plan_document(dataclasses.replace(checked, plan=plan))
    texts = TEXTS[Language.EN]
    assert doc.distribution.reason is None
    assert texts["caveat.coupling"] in doc.distribution.caveats
    assert texts["caveat.towing"] in doc.distribution.caveats


@pytest.mark.req("SI-03", "DO-03")
def test_the_steps_on_screen_say_what_the_document_says() -> None:
    from tlo_api.instructions import loading_instructions

    checked = reference()
    shown = loading_instructions(checked)
    assert shown is not None
    assert shown.voids_checked
    doc = plan_document(checked)
    texts = TEXTS[Language.EN]
    assert [s.rank for s in shown.steps] == [s.rank for s in doc.steps]
    for step, printed in zip(shown.steps, doc.steps, strict=True):
        expected = (texts["floor"] if step.on_floor
                    else f"{texts['steps.on']} {', '.join(map(str, step.support))}")  # fmt: skip
        assert printed.support == expected
        # Supports are loaded first (the validator refuses anything else).
        assert all(rank < step.rank for rank in step.support)
    # Every hint is given exactly once, on the step at which both sides of the void are loaded.
    assert sum(len(s.hints) for s in shown.steps) == len(checked.hints)
    for step in shown.steps:
        assert all(h.other_rank is None or h.other_rank < step.rank for h in step.hints)


@pytest.mark.req("SI-03", "AR-03")
def test_no_finding_is_lost_and_no_void_is_said_twice() -> None:
    from tlo_api.instructions import hint_key, loading_instructions

    checked = reference()
    shown = loading_instructions(checked)
    assert shown is not None
    hinted = {hint_key(h) for h in checked.hints}
    listed = {i for s in shown.steps for i in s.findings}
    for index, finding in enumerate(checked.findings):
        as_hint = (finding.code, finding.unit_ids, finding.measured) in hinted
        assert (index in listed) == (bool(finding.unit_ids) and not as_hint)


@pytest.mark.req("AR-07", "AR-03", "DM-03")
def test_a_refused_plan_has_no_steps_and_an_unchecked_void_rule_says_so() -> None:
    from tlo_api.instructions import loading_instructions

    checked = reference()
    # A refused plan is never a loading instruction (CLAUDE.md 2.2).
    assert loading_instructions(dataclasses.replace(checked, status=PlanStatus.REFUSED)) is None
    assert checked.rules is not None
    stowage = checked.rules.stowage.model_copy(update={"max_gap_cm": None})
    rules = checked.rules.model_copy(update={"stowage": stowage})
    unchecked = loading_instructions(check(checked.plan, rules))
    assert unchecked is not None
    assert not unchecked.voids_checked
    assert unchecked.max_gap_cm is None


@pytest.mark.req("SI-03", "AR-03")
def test_a_void_between_two_units_is_filled_at_the_later_step() -> None:
    from tlo_api.instructions import loading_instructions

    checked = reference()
    shown = loading_instructions(checked)
    assert shown is not None
    rank = {s.unit_id: s.rank for s in shown.steps}
    by_rank = {s.rank: s for s in shown.steps}
    between = [h for h in checked.hints if h.gap.wall is None]
    assert between  # the reference has voids between units: the test is not vacuous
    opposite = {"forward": "rearward", "rearward": "forward", "left": "right", "right": "left"}
    for hint in between:
        first, second = sorted((rank[hint.gap.unit_id], rank[hint.gap.towards]))
        later = by_rank[second]
        moved = later.unit_id != hint.gap.unit_id
        expected = opposite[hint.gap.direction.value] if moved else hint.gap.direction.value
        assert any(h.other_rank == first and h.size_cm == hint.gap.size_cm
                   and h.direction.value == expected for h in later.hints)  # fmt: skip
        if moved:
            assert second in by_rank[first].later_hints


@pytest.mark.req("DM-02", "SI-03")
def test_estimated_units_are_flagged_on_their_steps() -> None:
    from tlo_api.instructions import estimated_units, loading_instructions
    from tlo_domain.article import DataSource

    checked = reference(estimated=True)
    shown = loading_instructions(checked)
    assert shown is not None
    flagged = {s.unit_id for s in shown.steps if s.estimated}
    assert flagged
    for unit_id in flagged:
        article = checked.plan.unit(unit_id).article
        assert DataSource.ESTIMATED in (article.mass_source, article.dimensions_source)
    assert flagged <= estimated_units(checked.plan)


@pytest.mark.req("SI-05", "RE-01", "RE-02")
def test_the_last_step_shows_the_full_load_figures_of_the_top_bar() -> None:
    from tlo_api.figures import plan_figures
    from tlo_api.instructions import loading_instructions

    checked = reference()
    shown = loading_instructions(checked)
    assert shown is not None
    figures = plan_figures(checked)
    last = shown.steps[-1].load
    assert figures.axles  # the reference truck has axle data: the test is not vacuous
    assert last.mass_kg == figures.mass_kg
    assert [(a.tractor, a.label, a.load_kg, a.limit_kg) for a in last.axles] == [
        (a.tractor, a.label, a.load_kg, a.limit_kg) for a in figures.axles]  # fmt: skip
    assert all(a.lowest_kg <= a.load_kg for s in shown.steps for a in s.load.axles)
    masses = [s.load.mass_kg for s in shown.steps]
    assert masses == sorted(masses)  # loading only adds mass
    # Every step's centre of gravity lies inside the cargo space.
    interior = checked.plan.vehicle.interior.as_tuple()
    for step in shown.steps:
        assert all(0 <= c <= size for c, size in zip(step.load.centre_of_gravity.as_tuple(),
                                                       interior, strict=True))  # fmt: skip


@pytest.mark.req("SI-04", "EM-03")
def test_each_step_carries_the_validator_load_against_capacity() -> None:
    from tlo_api.instructions import loading_instructions
    from tlo_api.planning import reference as reference_tables
    from tlo_validator.loads import load_capacities

    checked = stacked()
    shown = loading_instructions(checked)
    assert shown is not None
    assert checked.rules is not None
    expected = {
        c.unit_id: c
        for c in load_capacities(checked.plan, checked.rules, reference_tables().compatibility)
    }
    assert any(s.capacity is not None and s.capacity.load_n > 0 for s in shown.steps)
    for step in shown.steps:
        found = expected[step.unit_id]
        assert step.capacity is not None
        assert (step.capacity.load_n, step.capacity.limit_n, step.capacity.nothing_on_top) == (
            found.design_n, found.limit_n, found.nothing_on_top)  # fmt: skip
    # Without a rule set the limits are unknown: no capacities and no axle figures.
    blind = loading_instructions(dataclasses.replace(checked, rules=None))
    assert blind is not None
    assert all(s.capacity is None and s.load.axles == [] for s in blind.steps)
