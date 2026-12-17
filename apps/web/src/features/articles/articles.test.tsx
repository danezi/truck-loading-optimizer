import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { DOCK } from "../../test/account";
import { DATA, dataServer, problem, type SentRequest } from "../../test/data-server";
import { json } from "../../test/plans";
import { renderApp } from "../../test/render";

const [PALLET] = DATA.articles;
const type = (label: string | RegExp, value: string) => {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
};
const press = (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

describe("[MA-01] articles", () => {
  it("lists the articles with size and weight, and the empty list with a way on", async () => {
    const { unmount } = renderApp({ path: "/articles", fetch: dataServer() });
    const row = await screen.findByRole("link", { name: /Drinks, Euro pallet/ });
    expect(row.textContent).toContain("120 × 80 × 125 cm");
    expect(row.textContent).toContain("480 kg");
    unmount();
    renderApp({
      path: "/articles",
      fetch: dataServer({ "GET /v1/articles": () => json([]) }),
    });
    expect(await screen.findByRole("heading", { name: "No article yet" })).toBeDefined();
    expect(screen.getByRole("link", { name: "New article" })).toBeDefined();
  });

  it("creates an article", async () => {
    const sent: SentRequest[] = [];
    const { router } = renderApp({ path: "/articles/new", fetch: dataServer({}, sent) });
    press("Save");
    expect(screen.getAllByText("Please fill this in.")).toHaveLength(6);
    expect(document.activeElement).toBe(screen.getByLabelText("Name"));
    type("Name", "Cable drum");
    type("Article number", "CD-1");
    type("Length", "80");
    type("Width", "80,5");
    type("Height", "60");
    type("Weight", "145");
    press("Save");
    expect(await screen.findByText("Saved")).toBeDefined();
    expect(router.state.location.pathname).toBe("/articles");
    expect(sent.find(({ method }) => method === "POST")?.body).toMatchObject({
      designation: "Cable drum",
      reference: "CD-1",
      shape: { kind: "box", size: { length_cm: 80, width_cm: 80.5, height_cm: 60 } },
      gross_mass_kg: 145,
      mass_source: "declared",
    });
  });

  it("shows what the server refuses at its field until the field is changed", async () => {
    const path = `/v1/articles/${PALLET.id}`;
    const answer = () =>
      problem(422, [
        { path: "reference", message: "already used" },
        { path: "lashing_points.0", message: "outside the goods" },
      ]);
    renderApp({
      path: `/articles/${PALLET.id}`,
      fetch: dataServer({ [`PUT ${path}`]: answer }),
    });
    const reference = await screen.findByLabelText("Article number");
    press("Save");
    expect(await screen.findByText("already used")).toBeDefined();
    expect(reference.getAttribute("aria-invalid")).toBe("true");
    expect(screen.getByText("outside the goods")).toBeDefined();
    type("Article number", "KE-111");
    expect(screen.queryByText("already used")).toBeNull();
  });

  it("asks before unsaved entries are lost", async () => {
    const { router } = renderApp({ path: "/articles/new", fetch: dataServer() });
    type("Name", "Cable drum");
    fireEvent.click(screen.getByRole("link", { name: "Fleet" }));
    const question = await screen.findByRole("dialog", { name: "Leave without saving?" });
    fireEvent.click(within(question).getByRole("button", { name: "Stay here" }));
    expect(router.state.location.pathname).toBe("/articles/new");
    expect(screen.getByDisplayValue("Cable drum")).toBeDefined();
    fireEvent.click(screen.getByRole("link", { name: "Fleet" }));
    fireEvent.click(await screen.findByRole("button", { name: "Leave" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Fleet" })).toBeDefined();
  });

  it("archives after a question", async () => {
    const sent: SentRequest[] = [];
    renderApp({ path: `/articles/${PALLET.id}`, fetch: dataServer({}, sent) });
    fireEvent.click(await screen.findByRole("button", { name: "Archive" }));
    const question = await screen.findByRole("dialog", { name: /Archive Drinks/ });
    expect(sent.some(({ path }) => path.endsWith("/archive"))).toBe(false);
    fireEvent.click(within(question).getByRole("button", { name: "Archive" }));
    await vi.waitFor(() => {
      expect(sent.some(({ path }) => path.endsWith("/archive"))).toBe(true);
    });
  });

  it("[SE-02] shows a reader the article without a way to change it", async () => {
    renderApp({ path: `/articles/${PALLET.id}`, account: DOCK, fetch: dataServer() });
    expect(await screen.findByText(/Your role may read this/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.getByLabelText("Name").closest("fieldset")?.disabled).toBe(true);
  });

  it("keeps dangerous goods and says they cannot be changed here", async () => {
    const article = {
      ...PALLET.article,
      dangerous_goods: { un_number: "1263", adr_class: "3", packing_group: "II" },
    };
    const sent: SentRequest[] = [];
    const answers = {
      [`GET /v1/articles/${PALLET.id}`]: () => json({ ...PALLET, article }),
    };
    renderApp({ path: `/articles/${PALLET.id}`, fetch: dataServer(answers, sent) });
    expect(await screen.findByText(/UN 1263/)).toBeDefined();
    press("Save");
    await screen.findByText("Saved");
    expect(sent.find(({ method }) => method === "PUT")?.body).toMatchObject({
      dangerous_goods: article.dangerous_goods,
    });
  });
});
