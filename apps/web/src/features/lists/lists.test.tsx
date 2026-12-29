// jsdom's own File cannot be sent with the fetch of Node.
import { File } from "node:buffer";

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DOCK, PLANNER } from "../../test/account";
import { DATA, dataServer, problem, type Answers, type SentRequest } from "../../test/data-server";
import { json } from "../../test/plans";
import { renderApp } from "../../test/render";

const [STORED] = DATA.lists;
const { tour, removal, wrong } = DATA.files;

function open(path: string, answers: Answers = {}, account = PLANNER) {
  const sent: SentRequest[] = [];
  const app = renderApp({ path, account, fetch: dataServer(answers, sent) });
  return { ...app, sent };
}
const press = (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const type = (label: string | RegExp, value: string) => {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
};
async function importFile(content: string, name: string) {
  press("Import a file");
  const dialog = within(await screen.findByRole("dialog", { name: "Import a file" }));
  fireEvent.change(dialog.getByLabelText("CSV or Excel file"), {
    target: { files: [new File([content], name)] },
  });
  fireEvent.click(dialog.getByRole("button", { name: "Import" }));
}
const lines = () => screen.getByRole("list", { name: "Lines" });
const saved = (sent: SentRequest[]) =>
  sent.find(({ method, path }) => method === "POST" && path === "/v1/load-lists");

describe("[LI-01] load lists", () => {
  it("lists them with lines and pieces", async () => {
    open("/lists");
    const row = await screen.findByRole("link", { name: /Tour 118/ });
    expect(row.textContent).toContain("Lines: 4 · pieces: 10");
  });

  it("enters a list by hand, completes it on the server and saves it", async () => {
    const answer = {
      load_list: { lines: [{ ...STORED.load_list.lines[0], id: "L1" }] },
      excluded: [],
      incomplete: [],
      findings: [],
    };
    const { sent, router } = open("/lists/new", {
      "POST /v1/load-lists/complete": () => json(answer),
      "POST /v1/load-lists/check": () => json({ findings: [] }),
    });
    press("Save");
    expect(await screen.findByText("Please fill this in.")).toBeDefined();
    type("Name of the list", "Removal");
    press("Save");
    expect(await screen.findByText("Not saved: add at least one item")).toBeDefined();

    press("Add an item");
    const dialog = within(await screen.findByRole("dialog", { name: "New item" }));
    fireEvent.click(dialog.getByRole("button", { name: "Add to the list" }));
    expect(dialog.getByText("Please fill this in.")).toBeDefined();
    const fill = (label: string, value: string) => {
      fireEvent.change(dialog.getByLabelText(new RegExp(`^${label}`)), { target: { value } });
    };
    fill("Name", "Books");
    fill("Pieces", "12");
    fill("Length", "60");
    fill("Width", "40");
    fill("Height", "35");
    fireEvent.click(dialog.getByRole("button", { name: "Add to the list" }));
    expect(within(lines()).getByRole("button", { name: /^Edit/ }).textContent).toContain("12 ×");

    press("Save");
    expect(await screen.findByText("Saved")).toBeDefined();
    expect(router.state.location.pathname).toBe("/lists");
    expect(saved(sent)?.body).toMatchObject({
      name: "Removal",
      lines: [{ id: "L1", quantity: 12, article: { mass_source: "estimated" } }],
    });
  });

  it("[LI-02] adds common items, which count as estimates", async () => {
    open("/lists/new", {
      "POST /v1/load-lists/complete": () =>
        json({ load_list: null, excluded: [], incomplete: [], findings: [] }),
      "POST /v1/load-lists/check": () => json({ findings: [] }),
    });
    press("Common items");
    const dialog = within(await screen.findByRole("dialog", { name: "Common items" }));
    const pieces = await dialog.findByLabelText(/^Pieces of (Moving box|Umzug|Carton)/);
    fireEvent.change(pieces, { target: { value: "1.5" } });
    expect(dialog.getByText(/Enter whole numbers/)).toBeDefined();
    fireEvent.change(pieces, { target: { value: "20" } });
    fireEvent.change(dialog.getByLabelText("Search"), { target: { value: "washing" } });
    expect(dialog.getAllByRole("listitem")).toHaveLength(1);
    // A choice that the search hides still counts.
    fireEvent.click(dialog.getByRole("button", { name: "Add to the list (1)" }));
    expect(lines().textContent).toContain("20 ×");
    expect(screen.getByText(/Lines added: 1/)).toBeDefined();
    fireEvent.click(within(lines()).getByRole("button", { name: /^Edit/ }));
    const edit = within(await screen.findByRole("dialog"));
    expect(edit.getByLabelText<HTMLSelectElement>("The size is").value).toBe("estimated");
  });

  it("[LI-04] keeps the stops in order and asks for a line's missing stop", async () => {
    open(`/lists/${STORED.id}`);
    await screen.findByText("Data complete, no problems found.");
    const names = () =>
      screen
        .getAllByLabelText<HTMLInputElement>(/^Name of stop/)
        .map((input) => input.value || input.placeholder);
    expect(names()).toEqual(["Market", "Riverside"]);
    press("Unload Riverside earlier");
    expect(names()).toEqual(["Riverside", "Market"]);
    press("Remove stop Market");
    expect(screen.getByText("Stop missing (2)")).toBeDefined();
    press("Choose a stop: Cable drum");
    const dialog = within(await screen.findByRole("dialog", { name: "Edit Cable drum" }));
    expect(document.activeElement).toBe(dialog.getByLabelText("Stop"));
  });

  it("[SE-02] shows a reader the list with its findings, without a way to change it", async () => {
    const answer = () =>
      json({
        ...STORED,
        findings: [{ code: "estimated_mass", severity: "warning", line_id: "L2", message: "x" }],
      });
    const { sent } = open(
      `/lists/${STORED.id}`,
      { [`GET /v1/load-lists/${STORED.id}`]: answer },
      DOCK,
    );
    expect(await screen.findByText("Weight is an estimate (1)")).toBeDefined();
    expect(lines().textContent).toContain("480 kg");
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Enter the weight/ })).toBeNull();
    expect(sent.some(({ method }) => method === "POST")).toBe(false);
  });

  it("[LI-06] changes a stored list in its place", async () => {
    const { sent } = open(`/lists/${STORED.id}`);
    expect(await screen.findByRole("heading", { level: 1, name: "Tour 118" })).toBeDefined();
    type("Name of the list", "Tour 120");
    press("Save");
    await screen.findByText("Saved");
    expect(sent.find(({ method }) => method === "PUT")).toMatchObject({
      path: `/v1/load-lists/${STORED.id}`,
      body: { ...STORED.load_list, name: "Tour 120" },
    });
  });
});

describe("[SA-02] file import", () => {
  it("imports a CSV file and saves the list", async () => {
    const { sent } = open("/lists/new");
    await importFile(tour.content, "Tour 121.csv");
    expect(await screen.findByText(/Lines added: 4/)).toBeDefined();
    expect(await screen.findByText(/Data complete, no problems found/)).toBeDefined();
    press("Save");
    await screen.findByText("Saved");
    // A stop is called what the file calls it.
    const stops = tour.answer.load_list?.stops.map((stop) => ({ ...stop, name: stop.id }));
    expect(saved(sent)?.body).toEqual({ ...tour.answer.load_list, stops, name: "Tour 121" });
  });

  it("imports nothing from a file with errors and shows each with its place", async () => {
    open("/lists/new");
    await importFile(wrong.content, "wrong.csv");
    const alert = await screen.findByText("Nothing imported. Errors in the file: 2");
    expect(alert).toBeDefined();
    expect(screen.getByText("Row 2, quantity:")).toBeDefined();
    expect(screen.getByText("Row 3, height_cm:")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("heading", { name: "Nothing in the list yet" })).toBeDefined();
  });

  it("takes the corrected file, also when its name is the same", async () => {
    open("/lists/new");
    await importFile(wrong.content, "tour.csv");
    await screen.findByText(/Nothing imported/);
    const dialog = within(screen.getByRole("dialog"));
    const input = dialog.getByLabelText("CSV or Excel file");
    fireEvent.click(input); // opens the browser's window, which tells nobody about a same choice
    expect(dialog.queryByText(/Nothing imported/)).toBeNull();
    fireEvent.change(input, { target: { files: [new File([tour.content], "tour.csv")] } });
    fireEvent.click(dialog.getByRole("button", { name: "Import" }));
    expect(await screen.findByText(/Lines added: 4/)).toBeDefined();
  });

  it("says so when the file can no longer be read", async () => {
    const { sent } = open("/lists/new");
    press("Import a file");
    const dialog = within(await screen.findByRole("dialog"));
    const file = new File(["x"], "tour.csv");
    file.arrayBuffer = () => Promise.reject(new DOMException("changed", "NotReadableError"));
    fireEvent.change(dialog.getByLabelText("CSV or Excel file"), { target: { files: [file] } });
    fireEvent.click(dialog.getByRole("button", { name: "Import" }));
    expect(await dialog.findByText(/the file has changed/)).toBeDefined();
    expect(sent.some(({ path }) => path.endsWith("/import"))).toBe(false);
  });

  it("asks for a file, and refuses one the server would not read", async () => {
    const { sent } = open("/lists/new");
    press("Import a file");
    const dialog = within(await screen.findByRole("dialog"));
    fireEvent.click(dialog.getByRole("button", { name: "Import" }));
    expect(dialog.getByText("Choose a file first.")).toBeDefined();
    fireEvent.change(dialog.getByLabelText("CSV or Excel file"), {
      target: { files: [new File([new Uint8Array(2_000_001)], "big.xlsx")] },
    });
    fireEvent.click(dialog.getByRole("button", { name: "Import" }));
    expect(dialog.getByText(/larger than 2 MB/)).toBeDefined();
    expect(sent.some(({ path }) => path.endsWith("/import"))).toBe(false);
  });
});

describe("[LI-01] working in the list", () => {
  const opened = async (answers: Answers = {}) => {
    const app = open(`/lists/${STORED.id}`, {
      "POST /v1/load-lists/check": () => json({ findings: [] }),
      ...answers,
    });
    await screen.findByRole("heading", { level: 1, name: "Tour 118" });
    return app;
  };
  const items = () => within(lines()).getAllByRole("listitem");

  it("gives a removed line back, and never loses the focus", async () => {
    await opened();
    press("Remove Cable drum");
    expect(items()).toHaveLength(3);
    expect(document.activeElement?.textContent).toContain("Window frames");
    expect(screen.getByText("Not saved yet")).toBeDefined();
    press("Undo");
    expect(items()).toHaveLength(4);
    expect(screen.queryByText("Not saved yet")).toBeNull();
    press("Remove stop Market");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Add a stop" }));
    press("Undo");
    expect(screen.queryByText("Stop missing (2)")).toBeNull();
  });

  it("[ST-05] shows the rear as the openings in use until other sides are ticked", async () => {
    await opened();
    const loading = within(screen.getByRole("group", { name: "Openings when loading" }));
    const box = (name: string) => loading.getByRole("checkbox", { name });
    expect(box("Rear doors").getAttribute("aria-checked")).toBe("true");
    expect(screen.getAllByText("Not declared: rear doors assumed.").length).toBeGreaterThan(0);
    expect(box("Left side (driving direction)").getAttribute("aria-checked")).toBe("false");
    expect(screen.queryByLabelText(/Forklift reach from the side wall/)).toBeNull();
    fireEvent.click(box("Left side (driving direction)"));
    expect(box("Left side (driving direction)").getAttribute("aria-checked")).toBe("true");
    expect(screen.getByText("Not saved yet")).toBeDefined();
    // A side open at loading asks for the forklift's reach; undeclared, 120 cm is assumed (ADR-0068).
    const reach = screen.getByLabelText<HTMLSelectElement>(/Forklift reach from the side wall/);
    expect(reach.selectedOptions[0]?.textContent).toBe("Not declared: 120 cm assumed");
    fireEvent.change(reach, { target: { value: "180" } });
    expect(reach.value).toBe("180");
    // The last ticked side stays, and the group says why.
    fireEvent.click(box("Rear doors"));
    fireEvent.click(box("Left side (driving direction)"));
    expect(box("Left side (driving direction)").getAttribute("aria-checked")).toBe("true");
    expect(screen.getByText(/At least one opening/)).toBeDefined();
    expect(screen.getAllByRole("group", { name: /^Openings at stop/ })).toHaveLength(
      STORED.load_list.stops.length,
    );
  });

  it("[ST-05] shows a stored fork reach in the user's units, read-only for a reader", async () => {
    const stored = () =>
      json({
        ...STORED,
        load_list: {
          ...STORED.load_list,
          loading_openings: ["rear", "left"],
          fork_side_reach_cm: 175,
        },
      });
    const { services } = open(
      `/lists/${STORED.id}`,
      { [`GET /v1/load-lists/${STORED.id}`]: stored },
      DOCK,
    );
    act(() => {
      services.preferences.setState({ units: "imperial" });
    });
    const reach = await screen.findByLabelText<HTMLSelectElement>(
      /Forklift reach from the side wall/,
    );
    // A stored reach outside the fixed list is still shown as it is.
    expect(reach.value).toBe("175");
    expect(reach.closest("fieldset")?.disabled).toBe(true);
    const labels = [...reach.options].map((option) => option.textContent);
    expect(labels[0]).toMatch(/^Not declared: 47\.2 in assumed$/);
    expect(labels).toContain("68.9 in");
    expect(screen.getByText(/within 23\.6 in of that wall/)).toBeDefined();
  });

  it("asks before the entries of a dialog are lost", async () => {
    await opened();
    fireEvent.click(within(lines()).getByRole("button", { name: /Cable drum ?2/ }));
    const dialog = await screen.findByRole("dialog", { name: "Edit Cable drum" });
    fireEvent.change(within(dialog).getByLabelText("Pieces"), { target: { value: "3" } });
    fireEvent.keyDown(dialog, { key: "Escape" });
    fireEvent.click(await screen.findByRole("button", { name: "Keep editing" }));
    expect(within(dialog).getByLabelText<HTMLInputElement>("Pieces").value).toBe("3");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    fireEvent.click(await screen.findByRole("button", { name: "Discard" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(items()[1]?.textContent).toContain("2 ×");
  });

  it("goes through the lines with the same finding one after the other", async () => {
    await opened();
    press("Remove stop Market");
    press("Choose a stop: Drinks, Euro pallet");
    let dialog = within(await screen.findByRole("dialog", { name: "Edit Drinks, Euro pallet" }));
    expect(dialog.getByText(/^1 of 2/)).toBeDefined();
    expect(dialog.getByText("This tour has stops, so every item needs one.")).toBeDefined();
    fireEvent.change(dialog.getByLabelText("Stop"), { target: { value: "Riverside" } });
    fireEvent.click(dialog.getByRole("button", { name: "Apply and next" }));
    dialog = within(await screen.findByRole("dialog", { name: "Edit Cable drum" }));
    fireEvent.change(dialog.getByLabelText("Stop"), { target: { value: "Riverside" } });
    fireEvent.click(dialog.getByRole("button", { name: "Apply" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(screen.queryByText(/Stop missing/)).toBeNull();
  });

  it("puts chosen goods at the chosen stop and says which", async () => {
    const { sent } = await opened();
    press("Our articles");
    const dialog = within(await screen.findByRole("dialog", { name: "Our articles" }));
    fireEvent.change(await dialog.findByLabelText("Pieces of Books"), { target: { value: "5" } });
    fireEvent.change(dialog.getByLabelText("Stop"), { target: { value: "Market" } });
    fireEvent.click(dialog.getByRole("button", { name: "Add to the list (1)" }));
    expect(screen.getByText(/Lines added for stop 1: Market/)).toBeDefined();
    press("Save");
    await screen.findByText("Saved");
    // The article's own estimate goes into the list as it is (DM-02).
    const body = sent.find(({ method }) => method === "PUT")?.body as { lines: unknown[] };
    expect(body.lines[4]).toMatchObject({
      stop_id: "Market",
      quantity: 5,
      article: { gross_mass_kg: 50.4, mass_low_kg: 8.4, mass_source: "estimated" },
    });
  });

  it("takes no entries while it is saved, so that none misses the request", async () => {
    let finish: (answer: Response) => void = () => undefined;
    const waiting = new Promise<Response>((resolve) => {
      finish = resolve;
    });
    await opened({ [`PUT /v1/load-lists/${STORED.id}`]: () => waiting });
    type("Name of the list", "Tour 120");
    press("Save");
    const name = screen.getByLabelText("Name of the list");
    await waitFor(() => {
      expect(name.closest("[inert]")).not.toBeNull();
    });
    finish(problem(500));
    expect(await screen.findByText(/the server could not answer/)).toBeDefined();
    expect(name.closest("[inert]")).toBeNull();
  });
});

describe("[SA-05] missing and suspicious data", () => {
  it("shows every finding before anything is computed, with a way to put it right", async () => {
    const { sent } = open("/lists/new");
    await importFile(removal.content, "removal.csv");
    const region = within(await screen.findByRole("region", { name: "Check the data" }));
    expect(region.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual([
      "Size missing (1)",
      "Weight is an estimate (1)",
      "Size and weight do not go together (1)",
      "Fragility unknown (1)",
    ]);
    // The estimate is a range, never a figure that looks measured.
    expect(lines().textContent).toMatch(/kg to [\d.,]+ kg \(estimated\)/);

    // A list that cannot be planned is not saved.
    press("Save");
    expect(await screen.findByText(/Not saved. Findings to fix first: 1/)).toBeDefined();
    expect(saved(sent)).toBeUndefined();

    press("Enter the size: Washing machine");
    const dialog = within(await screen.findByRole("dialog", { name: "Edit Washing machine" }));
    expect(document.activeElement).toBe(dialog.getByLabelText("Length"));
    for (const [label, value] of [
      ["Length", "60"],
      ["Width", "55"],
      ["Height", "85"],
    ] as const) {
      fireEvent.change(dialog.getByLabelText(label), { target: { value } });
    }
    fireEvent.click(dialog.getByRole("button", { name: "Apply" }));
    await waitFor(() => {
      expect(screen.queryByText("Size missing (1)")).toBeNull();
    });
    press("Save");
    expect(await screen.findByText("Saved")).toBeDefined();
    expect(saved(sent)?.body).toMatchObject({
      name: "removal",
      lines: [
        {
          id: "L2",
          article: {
            gross_mass_kg: 70,
            shape: { kind: "box", size: { length_cm: 60, width_cm: 55, height_cm: 85 } },
          },
        },
        { id: "L3" },
        { id: "L4" },
      ],
    });
  });

  it("says when the data could not be checked and asks again", async () => {
    let up = false;
    open(`/lists/${STORED.id}`, {
      "POST /v1/load-lists/check": () => (up ? undefined : problem(500)),
    });
    await screen.findByRole("button", { name: "Try again" }, { timeout: 5000 });
    expect(screen.getByText("The data could not be checked")).toBeDefined();
    expect(screen.queryByText("Data complete, no problems found.")).toBeNull();
    press("Save");
    expect(
      await screen.findByText(/Not saved: the server could not answer/, {}, { timeout: 5000 }),
    ).toBeDefined();
    up = true;
    press("Try again");
    expect(await screen.findByText("Data complete, no problems found.")).toBeDefined();
  });
});
