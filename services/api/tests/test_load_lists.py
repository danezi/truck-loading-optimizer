"""Tests for the load list, common item and import API (plan step P1.29).

Acceptance criteria: malformed or oversized files are rejected with line-level errors; imported
data goes through the same data-quality checks as manual input.
"""

from __future__ import annotations

import re
import secrets
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import Engine
from tlo_api.auth.admin import create_tenant
from tlo_api.auth.deps import current_principal
from tlo_api.auth.principal import Grant, Principal, PrincipalKind, Role
from tlo_api.load_lists import _cell
from tlo_api.main import create_app
from tlo_api.settings import Environment, Settings

TEST = Settings(env=Environment.TEST)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV = (b"designation;quantity;length_cm;width_cm;height_cm;gross_mass_kg;categories;stop\n"
       b"Moving box;10;60;40;40;15;general;S1\n"
       b"Lamp;1;30;30;60;;electronics;S1\n"
       b"Feather box;1;100;100;100;0,1;general;S2\n"
       b"Picture;1;;;;5;glass;S2\n")  # fmt: skip


def planner_client() -> TestClient:
    """An app without a database, signed in as a planner (no storage needed)."""
    app = create_app(TEST)
    planner = Principal(
        uuid.uuid4(), uuid.uuid4(), frozenset({Grant(Role.PLANNER)}), PrincipalKind.USER
    )
    app.dependency_overrides[current_principal] = lambda: planner
    return TestClient(app, raise_server_exceptions=False)


def drafts_from_csv() -> list[dict[str, Any]]:
    from tlo_api.imports import parse_csv

    return [d.model_dump(mode="json") for d in parse_csv(CSV).drafts]


# --- without a database ------------------------------------------------------------------------


@pytest.mark.req("LI-02", "DM-02")
def test_common_items_have_typical_values() -> None:
    items = planner_client().get("/v1/items").json()
    assert "washing-machine" in {i["id"] for i in items}
    assert all(i["length_cm"] > 0 and i["gross_mass_kg"] > 0 for i in items)
    assert {(i["dimensions_source"], i["mass_source"]) for i in items} == {
        ("estimated", "estimated")}  # fmt: skip


@pytest.mark.req("SA-02", "SA-05", "IN-06")
def test_an_import_goes_through_the_same_checks_as_manual_input() -> None:
    api = planner_client()
    imported = api.post("/v1/load-lists/import?name=Move", content=CSV,
                        headers={"content-type": "text/csv"})  # fmt: skip
    assert imported.status_code == 200
    manual = api.post("/v1/load-lists/complete", json={"name": "Move",
                                                       "drafts": drafts_from_csv()})  # fmt: skip
    assert imported.json() == manual.json()  # one path for both (SA-02)
    body = imported.json()
    codes = {f["code"] for f in body["findings"]}
    assert "estimated_mass" in codes  # the lamp had no weight (DM-02)
    assert "suspicious_density" in codes  # a 1 m³ box of 0.1 kg (SA-05)
    assert "stop_order_assumed" in codes  # no stop_sequence column: assumed and reported
    assert [e["line_id"] for e in body["excluded"]] == ["L5"]  # file row 5: no size (DM-01)
    # The line comes back as it was given, so that the user only adds what is missing.
    assert body["incomplete"] == [d for d in drafts_from_csv() if d["id"] == "L5"]
    stops = body["load_list"]["stops"]
    assert [(s["id"], s["sequence"]) for s in stops] == [("S1", 1), ("S2", 2)]


@pytest.mark.req("SA-02", "IN-06")
def test_a_bad_file_is_refused_with_row_and_column() -> None:
    api = planner_client()
    bad = api.post("/v1/load-lists/import", content=b"designation;quantity\nBox;many\n",
                   headers={"content-type": "text/csv; charset=utf-8"})  # fmt: skip
    error = bad.json()["error"]
    assert (bad.status_code, error["code"]) == (422, "validation_error")
    assert [d["path"] for d in error["details"]] == ["rows.2.quantity"]
    wrong_type = api.post("/v1/load-lists/import", content=b"{}",
                          headers={"content-type": "application/json"})  # fmt: skip
    assert wrong_type.status_code == 415
    garbage = api.post("/v1/load-lists/import", content=b"\x00\x01", headers={"content-type": XLSX})
    assert garbage.json()["error"]["details"][0]["path"] == "rows.0.file"


@pytest.mark.req("SA-02")
def test_mixed_stops_are_reported_not_guessed() -> None:
    api = planner_client()
    mixed = (
        b"designation;length_cm;width_cm;height_cm;gross_mass_kg;stop\n"
        b"A;10;10;10;1;S1\nB;10;10;10;1;\n"
    )
    response = api.post("/v1/load-lists/import", content=mixed,
                        headers={"content-type": "text/csv"})  # fmt: skip
    assert response.status_code == 422
    assert "stop" in response.json()["error"]["details"][0]["message"]


@pytest.mark.req("LI-04", "SA-02")
def test_a_stop_sequence_column_sets_the_unloading_order() -> None:
    api = planner_client()
    ordered = CSV.replace(b";stop\n", b";stop;stop_sequence\n").replace(b";S1\n", b";S1;2\n")
    ordered = ordered.replace(b";S2\n", b";S2;1\n")
    body = api.post("/v1/load-lists/import", content=ordered,
                    headers={"content-type": "text/csv"}).json()  # fmt: skip
    stops = body["load_list"]["stops"]
    assert [(s["id"], s["sequence"]) for s in stops] == [("S1", 2), ("S2", 1)]
    assert "stop_order_assumed" not in {f["code"] for f in body["findings"]}


@pytest.mark.req("IN-06")
@settings(max_examples=300, deadline=None)
@given(text=st.text(alphabet=st.sampled_from(list("ab =+-@,;\t\r\n'")), max_size=30))
def test_no_exported_text_can_start_a_formula(text: str) -> None:
    out = _cell(text)
    for position in range(len(out)):
        if position == 0 or out[position - 1] in ",;\t\r\n":
            assert not re.match(r"[ ]*[=+\-@\t\r]", out[position:]), (text, out)


def test_list_routes_answer_503_without_a_database() -> None:
    assert planner_client().get("/v1/load-lists").status_code == 503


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


def signed_in(engines: tuple[Engine, Engine], roles: tuple[str, ...] = ("planner",)
              ) -> tuple[TestClient, dict[str, str], uuid.UUID]:  # fmt: skip
    owner, api = engines
    password = secrets.token_urlsafe(18)
    tenant = create_tenant(owner, "Acme", "admin", password)
    client = TestClient(create_app(Settings(env=Environment.TEST, login_rate_per_min=1000),
                                   engine=api), raise_server_exceptions=False)  # fmt: skip

    def sign_in(login: str) -> dict[str, str]:
        token = client.post(
            "/v1/auth/login", json={"tenant": str(tenant), "login": login, "password": password}
        ).json()["token"]
        return {"Authorization": f"Bearer {token}"}

    admin = sign_in("admin")
    client.post(
        "/v1/users",
        headers=admin,
        json={"login": "user-1", "password": password, "roles": [{"role": r} for r in roles]},
    )
    return client, sign_in("user-1"), tenant


@pytest.mark.req("LI-01", "LI-06", "IN-06")
def test_a_list_is_saved_edited_and_exported_to_csv_that_imports_again(
    engines: tuple[Engine, Engine],
) -> None:
    client, planner, _ = signed_in(engines)
    completed = client.post("/v1/load-lists/import?name=Move", content=CSV, headers={
        **planner, "content-type": "text/csv"}).json()  # fmt: skip
    load_list = completed["load_list"]
    saved = client.post("/v1/load-lists", headers=planner, json=load_list)
    assert saved.status_code == 201
    list_id = saved.json()["id"]
    assert {f["code"] for f in saved.json()["findings"]} >= {"estimated_mass"}
    load_list["lines"][0]["quantity"] = 12  # LI-06: the list stays editable
    assert (
        client.put(f"/v1/load-lists/{list_id}", headers=planner, json=load_list).status_code == 200
    )
    read = client.get(f"/v1/load-lists/{list_id}", headers=planner).json()
    assert read["load_list"]["lines"][0]["quantity"] == 12
    listing = client.get("/v1/load-lists", headers=planner).json()
    assert listing[0]["units"] == 12 + 1 + 1
    assert listing[0]["lines"] == 3
    load_list["stops"] = [{"id": "S1", "sequence": 2}, {"id": "S2", "sequence": 1}]
    load_list["lines"][2]["article"]["dimensions_source"] = "measured"
    client.put(f"/v1/load-lists/{list_id}", headers=planner, json=load_list)
    stored = client.get(f"/v1/load-lists/{list_id}", headers=planner).json()["load_list"]
    exported = client.get(f"/v1/load-lists/{list_id}/export.csv", headers=planner)
    assert exported.headers["content-type"].startswith("text/csv")
    again = client.post("/v1/load-lists/import?name=Move", content=exported.content, headers={
        **planner, "content-type": "text/csv"})  # fmt: skip
    assert again.status_code == 200
    # Lossless: sources, estimated weight band, stop order, everything comes back.
    assert again.json()["load_list"] == stored


@pytest.mark.req("IN-06", "SA-05")
def test_data_the_csv_cannot_carry_is_refused_not_dropped(engines: tuple[Engine, Engine]) -> None:
    client, planner, _ = signed_in(engines)
    load_list = client.post("/v1/load-lists/import", content=CSV, headers={
        **planner, "content-type": "text/csv"}).json()["load_list"]  # fmt: skip
    load_list["lines"][1]["value"] = 250  # a field the CSV format has no column for
    list_id = client.post("/v1/load-lists", headers=planner, json=load_list).json()["id"]
    refused = client.get(f"/v1/load-lists/{list_id}/export.csv", headers=planner)
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "not_exportable")
    assert [d["path"] for d in refused.json()["error"]["details"]] == ["lines.1"]


@pytest.mark.req("IN-06")
def test_an_export_cannot_carry_spreadsheet_formulas(engines: tuple[Engine, Engine]) -> None:
    client, planner, _ = signed_in(engines)
    risky = (
        b"designation;length_cm;width_cm;height_cm;gross_mass_kg;remarks\n"
        b"=HYPERLINK(1);10;10;10;1;\"x,=cmd|' /C calc'!A0\"\n"
    )
    load_list = client.post("/v1/load-lists/import", content=risky, headers={
        **planner, "content-type": "text/csv"}).json()["load_list"]  # fmt: skip
    list_id = client.post("/v1/load-lists", headers=planner, json=load_list).json()["id"]
    exported = client.get(f"/v1/load-lists/{list_id}/export.csv", headers=planner).text
    assert "\n'=HYPERLINK(1);" in exported
    assert "x,'=cmd" in exported  # also after a separator a spreadsheet may split on (T08)


@pytest.mark.req("SE-02", "SE-05")
def test_lists_stay_with_their_tenant_and_roles(engines: tuple[Engine, Engine]) -> None:
    client, planner, _ = signed_in(engines)
    load_list = client.post("/v1/load-lists/import", content=CSV, headers={
        **planner, "content-type": "text/csv"}).json()["load_list"]  # fmt: skip
    list_id = client.post("/v1/load-lists", headers=planner, json=load_list).json()["id"]
    other, other_planner, _ = signed_in(engines)
    assert other.get(f"/v1/load-lists/{list_id}", headers=other_planner).status_code == 404
    assert other.put(f"/v1/load-lists/{list_id}", headers=other_planner,
                     json=load_list).status_code == 404  # fmt: skip
    assert other.get(f"/v1/load-lists/{list_id}/export.csv",
                     headers=other_planner).status_code == 404  # fmt: skip
    driver_client, driver, _ = signed_in(engines, ("driver",))
    assert driver_client.get("/v1/load-lists", headers=driver).status_code == 403
    loader_client, loader, _ = signed_in(engines, ("dock_manager",))
    assert loader_client.post("/v1/load-lists", headers=loader, json=load_list).status_code == 403
