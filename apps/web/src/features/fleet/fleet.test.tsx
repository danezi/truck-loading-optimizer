import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { NO_NUMBER, type NumberValue } from "../../lib/fields";
import { ADMIN, DOCK } from "../../test/account";
import { DATA, dataServer, problem, type SentRequest } from "../../test/data-server";
import { renderApp } from "../../test/render";
import {
  catalogueCopy,
  catalogueValues,
  emptyVehicle,
  supportsFor,
  unverified,
  vehicleField,
  vehicleSchema,
  vehicleValues,
  withAxle,
  type CatalogEntry,
  type Vehicle,
  type VehicleValues,
} from "./vehicle";

const NAMES = { front: "Front axle", rear: "Rear axle", kingpin: "Kingpin", coupling: "Coupling" };
const [STORED] = DATA.vehicles;
const typed = (text: string): NumberValue => ({ text });

function model(id: string): CatalogEntry {
  const entry = DATA.catalogue.find((e) => e.id === id);
  if (entry === undefined) {
    throw new Error(`no model ${id} in the fixture`);
  }
  return entry;
}

function edited(base: Vehicle, patch: Partial<VehicleValues>) {
  const values = { ...vehicleValues(base, null, "metric", "en"), ...patch };
  return vehicleSchema(values, { system: "metric", base, entry: null }).safeParse(values);
}
const errors = (result: ReturnType<typeof edited>) =>
  Object.fromEntries(result.error?.issues.map((i) => [i.path.join("."), i.message]) ?? []);

const type = (label: string | RegExp, value: string) => {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
};
const save = () => {
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
};

describe("[FL-01] vehicles in the form", () => {
  it("gives a stored vehicle back unchanged when nothing was edited", () => {
    const sideDoor = { wall: "left", offset_cm: 100, sill_cm: 0, width_cm: 120, height_cm: 180 };
    const van = {
      ...STORED.vehicle,
      openings: [...STORED.vehicle.openings, sideDoor],
    } as Vehicle;
    for (const base of [STORED.vehicle, van]) {
      const values = vehicleValues(base, "north", "imperial", "fr");
      const rules = { system: "imperial", base, entry: null } as const;
      expect(vehicleSchema(values, rules).parse(values)).toEqual({ vehicle: base, site: "north" });
    }
  });

  it("finds figures that contradict each other", () => {
    expect(errors(edited(STORED.vehicle, { doorWidth: typed("250") }))).toEqual({
      doorWidth: "door",
    });
    expect(errors(edited(STORED.vehicle, { tare: typed("7490") }))).toEqual({ tare: "tare" });
    expect(errors(edited(STORED.vehicle, { payload: typed("2891") }))).toEqual({
      payload: "payload",
    });
  });

  it("never guesses a figure of a new vehicle", () => {
    const values = emptyVehicle("", NAMES);
    const rules = { system: "metric", base: null, entry: null } as const;
    const missing = errors(vehicleSchema(values, rules).safeParse(values));
    for (const field of ["length", "doorHeight", "gross", "tare", "payload"]) {
      expect(missing[field]).toBe("required");
    }
    expect(missing["supports.0.x"]).toBe("required");
    expect(missing["supports.1.maxLoad"]).toBe("required");
  });

  it("gives each kind of vehicle the supports it needs", () => {
    const kinds = (kind: Parameters<typeof supportsFor>[0]) =>
      supportsFor(kind, NAMES).map((s) => s.kind);
    expect(kinds("semi_trailer")).toEqual(["kingpin", "axle_group"]);
    expect(kinds("centre_axle_trailer")).toEqual(["drawbar_coupling", "axle_group"]);
    expect(kinds("drawbar_trailer")).toEqual(["axle_group", "axle_group"]);
    expect(kinds("container")).toEqual([]);
    const more = withAxle(withAxle(supportsFor("van", NAMES), "Rear axle"), "Rear axle");
    expect(new Set(more.map((s) => s.label)).size).toBe(4);
  });

  it("[LI-04] never widens a stored side door, and lets an open side follow the body", () => {
    const door = {
      wall: "left",
      offset_cm: 100,
      sill_cm: 0,
      width_cm: 120,
      height_cm: 180,
    } as const;
    const { length_cm, height_cm } = STORED.vehicle.interior;
    const side = {
      wall: "right",
      offset_cm: 0,
      sill_cm: 0,
      width_cm: length_cm,
      height_cm,
    } as const;
    const van = {
      ...STORED.vehicle,
      openings: [...STORED.vehicle.openings, door, side],
    };
    expect(edited(van, { length: typed("621") }).data?.vehicle.openings.slice(1)).toEqual([
      door,
      { ...side, width_cm: 621 },
    ]);
    expect(errors(edited(van, { length: typed("219"), doorWidth: typed("200") }))).toEqual({
      length: "sideDoor",
    });
  });

  it("[ST-05] keeps a stored roof opening and refuses a body too small for it", () => {
    const roof = { offset_x_cm: 100, offset_y_cm: 0, length_cm: 300, width_cm: 240 };
    const open = { ...STORED.vehicle, roof_openings: [roof] };
    expect(edited(open, { length: typed("620") }).data?.vehicle.roof_openings).toEqual([roof]);
    expect(errors(edited(open, { length: typed("399") }))).toEqual({ length: "roofOpening" });
  });

  it("[RE-04] keeps a stored load sharing and refuses axles that no longer match it", () => {
    const supports = STORED.vehicle.supports.map((support, index) => ({
      ...support,
      tare_load_kg: index === 0 ? 2000 : 1500,
    }));
    const pair = {
      supports: supports.map((support) => support.label),
      first_share_min: 0.4,
      first_share_max: 0.4,
      lift_control: "unknown" as const,
    };
    const shared = { ...STORED.vehicle, supports, load_sharing: [pair] };
    expect(edited(shared, {}).data?.vehicle.load_sharing).toEqual([pair]);
    const renamed = { ...shared, load_sharing: [{ ...pair, supports: ["x", "y"] }] };
    expect(errors(edited(renamed, {}))).toEqual({ supports: "loadSharing" });
    const untared = { ...shared, supports: supports.map((s) => ({ ...s, tare_load_kg: null })) };
    expect(errors(edited(untared, {}))).toEqual({ supports: "loadSharing" });
  });

  it("[TE-02] keeps a stored bulkhead layout and refuses a body too short for it", () => {
    const layout = {
      bulkheads: [
        { label: "B1", min_x_cm: 200, max_x_cm: 400, step_cm: 50, thickness_cm: 6, rigid: true },
      ],
      bands: [
        { label: "frozen", temperature_min_c: -20, temperature_max_c: -18 },
        { label: "chilled", temperature_min_c: 2, temperature_max_c: 6 },
      ],
    };
    const cold = { ...STORED.vehicle, multi_temperature: layout };
    expect(edited(cold, { length: typed("620") }).data?.vehicle.multi_temperature).toEqual(layout);
    expect(errors(edited(cold, { length: typed("406") }))).toEqual({ length: "bulkhead" });
  });

  it("opens the sides along the whole body", () => {
    const open = edited(STORED.vehicle, { openSides: true }).data?.vehicle.openings;
    expect(open?.map(({ wall, width_cm }) => [wall, width_cm])).toEqual([
      ["rear", 240],
      ["left", 620],
      ["right", 620],
    ]);
    expect(edited(STORED.vehicle, { openSides: false }).data?.vehicle.openings).toHaveLength(1);
  });

  it("finds the field of the server's answer", () => {
    expect(vehicleField("vehicle.weights.tare_kg")).toBe("tare");
    expect(vehicleField("changes.payload_kg")).toBe("payload");
    expect(vehicleField("vehicle.zones.0")).toBeNull();
  });
});

describe("[FL-01] fleet", () => {
  it("lists the vehicles and says which figure is an estimate", async () => {
    renderApp({ path: "/fleet", fetch: dataServer() });
    const row = await screen.findByRole("link", { name: /Truck 7.5 t, no. 4/ });
    expect(row.textContent).toContain("B-TL 1204");
    expect(row.textContent).toContain("2,890 kg payload");
    expect(row.textContent).toContain("Empty weight estimated");
  });

  it("changes a vehicle", async () => {
    const sent: SentRequest[] = [];
    renderApp({ path: `/fleet/${STORED.id}`, fetch: dataServer({}, sent) });
    expect(await screen.findByText(/Copied from the catalogue model rigid-7t5/)).toBeDefined();
    type("Empty weight", "4650");
    type("Payload", "2840");
    type("Empty weight from", "registration");
    save();
    expect(await screen.findByText("Saved")).toBeDefined();
    expect(sent.find(({ method }) => method === "PUT")?.body).toEqual({
      site_id: STORED.site_id,
      vehicle: {
        ...STORED.vehicle,
        weights: {
          gross_vehicle_weight_kg: 7490,
          tare_kg: 4650,
          payload_kg: 2840,
          tare_source: "registration",
        },
      },
    });
  });

  it("enters an own vehicle with its axles", async () => {
    const sent: SentRequest[] = [];
    renderApp({ path: "/fleet/new?model=own", fetch: dataServer({}, sent) });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Enter my own vehicle" }),
    ).toBeDefined();
    type("Kind of vehicle", "semi_trailer");
    type("Body", "curtainsider");
    expect(
      screen.getByLabelText(/Can also be loaded from both sides/).getAttribute("aria-checked"),
    ).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Add an axle" }));
    expect(screen.getAllByLabelText(/^Name of the (axle|kingpin)/)).toHaveLength(3);
    fireEvent.click(screen.getAllByRole("button", { name: "Remove" })[0] ?? document.body);
    type("Name", "Trailer 12");
    const figures = {
      "Inner length": 1360,
      "Inner width": 245,
      "Inner height": 270,
      "Rear door width": 245,
      "Rear door height": 260,
      "Gross vehicle weight": 35000,
      "Empty weight": 7000,
      Payload: 28000,
    };
    for (const [label, value] of Object.entries(figures)) {
      type(label, String(value));
    }
    const [pin, axles] = screen.getAllByLabelText("Distance from the front wall");
    const [pinLoad, axleLoad] = screen.getAllByLabelText("Permitted load");
    for (const [input, value] of [
      [pin, "160"],
      [axles, "930"],
      [pinLoad, "12000"],
      [axleLoad, "24000"],
    ] as const) {
      fireEvent.change(input ?? document.body, { target: { value } });
    }
    type("Number of axles", "3");
    type(/Distance between the axles/, "131");
    save();
    await screen.findByText("Saved");
    expect(sent.find(({ method }) => method === "POST")?.body).toMatchObject({
      site_id: null,
      vehicle: {
        name: "Trailer 12",
        kind: "semi_trailer",
        body_type: "curtainsider",
        openings: [{ wall: "rear" }, { wall: "left", width_cm: 1360 }, { wall: "right" }],
        supports: [
          { kind: "kingpin", x_cm: 160, max_load_kg: 12000, axle_count: 1 },
          { kind: "axle_group", x_cm: 930, axle_count: 3, axle_spacing_cm: 131 },
        ],
      },
    });
  });

  it("[SE-02] offers a writer of one site only that site", async () => {
    const [site] = DATA.sites;
    const account = {
      ...ADMIN,
      roles: [{ role: "data_manager" as const, site_id: site?.id ?? null }],
    };
    renderApp({ path: "/fleet/new?model=own", account, fetch: dataServer() });
    const places = await screen.findByLabelText<HTMLSelectElement>("Site");
    await screen.findByRole("option", { name: "Depot North" });
    expect([...places.options].map((option) => option.text)).toEqual(["Depot North"]);
  });

  it("[SE-02] shows a reader the vehicle without a way to change it", async () => {
    renderApp({ path: `/fleet/${STORED.id}`, account: DOCK, fetch: dataServer() });
    expect(await screen.findByText(/Read only/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });
});

describe("[FL-08, LO-09] vehicle catalogue", () => {
  it("shows every value of every model with its status and its source", async () => {
    renderApp({ path: "/fleet/new", fetch: dataServer() });
    expect(await screen.findByText(/only a starting point/)).toBeDefined();
    for (const entry of DATA.catalogue) {
      const table = within(await screen.findByLabelText(entry.name));
      const rows = table.getAllByRole("row", { hidden: true }).slice(1);
      const known = [...entry.values, entry.licence];
      expect(rows).toHaveLength(known.length);
      for (const [index, value] of known.entries()) {
        const text = rows[index]?.textContent ?? "";
        const words = { verified: "Verified", unverified: "Unverified", derived: "Derived" };
        expect(text).toContain({ ...words, missing: "Missing", user: "Your value" }[value.status]);
        if (value.source) {
          expect(text).toContain(value.source.split(/https:/)[0]);
        } else {
          expect(value.status).toBe("missing");
        }
      }
    }
  });

  it("copies a model only after the unverified values are confirmed", async () => {
    const sent: SentRequest[] = [];
    renderApp({ path: "/fleet/new", fetch: dataServer({}, sent) });
    fireEvent.click(await screen.findByRole("link", { name: /Use this model: 20' general/ }));
    expect(await screen.findAllByText("Unverified catalogue value: check it")).not.toHaveLength(0);
    save();
    const confirm = screen.getByLabelText(/I have compared these values/);
    expect(confirm.getAttribute("aria-invalid")).toBe("true");
    expect(sent.some(({ method }) => method === "POST")).toBe(false);
    const entry = model("container-20-gp");
    const tare = entry.values.find(({ field }) => field === "tare_kg")?.value ?? 0;
    type("Empty weight", String(tare - 10));
    expect(screen.getByText("Your own value")).toBeDefined();
    fireEvent.click(confirm);
    save();
    await screen.findByText("Saved");
    expect(sent.find(({ method }) => method === "POST")).toMatchObject({
      path: "/v1/vehicles/from-catalogue",
      body: {
        entry_id: entry.id,
        name: entry.name,
        changes: { tare_kg: tare - 10 },
        accept_unverified: true,
        supports: [],
      },
    });
  });

  it("leaves empty what the catalogue does not know", () => {
    const entry = model("semi-trailer-standard");
    const values = catalogueValues(entry, "", NAMES, "metric", "en");
    expect(values.length.text).not.toBe("");
    expect(values.payload).toEqual(NO_NUMBER);
    expect(unverified(entry, values)).toEqual(["length", "width"]);
    expect(unverified(entry, { ...values, length: typed("1360") })).toEqual(["width"]);
  });

  it("counts a value typed again as the user's own, also when it is the same", () => {
    const entry = model("semi-trailer-standard");
    const values = {
      ...catalogueValues(entry, "", NAMES, "metric", "en"),
      length: typed("1360.0"),
    };
    expect(unverified(entry, values)).toEqual(["width"]);
    const vehicle = {
      ...STORED.vehicle,
      interior: { ...STORED.vehicle.interior, length_cm: 1360 },
    };
    const copy = catalogueCopy(entry, values, { vehicle, site: null });
    expect(copy.changes).toMatchObject({ interior_length_cm: 1360 });
    expect(copy.changes).not.toHaveProperty("interior_width_cm");
  });

  it("asks before the way back to the catalogue loses the figures", async () => {
    renderApp({ path: "/fleet/new", fetch: dataServer() });
    fireEvent.click(await screen.findByRole("link", { name: "Enter my own vehicle" }));
    type("Inner length", "620");
    fireEvent.click(screen.getByRole("link", { name: "Choose a model" }));
    fireEvent.click(await screen.findByRole("button", { name: "Stay here" }));
    expect(screen.getByDisplayValue("620")).toBeDefined();
  });

  it("shows the server's answer about a copied value at its field", async () => {
    const answer = () => problem(422, [{ path: "changes.payload_kg", message: "too much" }]);
    renderApp({
      path: "/fleet/new?model=container-20-gp",
      fetch: dataServer({ "POST /v1/vehicles/from-catalogue": answer }),
    });
    fireEvent.click(await screen.findByLabelText(/I have compared these values/));
    type("Payload", "20000");
    save();
    expect(await screen.findByText("too much")).toBeDefined();
    expect(screen.getByLabelText("Payload").getAttribute("aria-invalid")).toBe("true");
  });
});
