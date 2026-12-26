import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { formatDate, formatDateTime } from "../../lib/dates";
import { ADMIN, PLANNER } from "../../test/account";
import type { SentRequest } from "../../test/data-server";
import { IDS, integrationsState, SECRETS } from "../../test/integrations";
import { integrationsServer } from "../../test/integrations-server";
import { renderApp } from "../../test/render";
import type { Account } from "../../stores/session";
import { keyState, SOON_DAYS } from "./status";
import type { StoredKey } from "./queries";

const SITE_ADMIN: Account = {
  ...ADMIN,
  login: "site-admin",
  roles: [{ role: "admin", site_id: "00000000-0000-4000-8000-00000000005e" }],
};

function open(path = "/settings/integrations", options: { off?: boolean; empty?: boolean } = {}) {
  const sent: SentRequest[] = [];
  const state = integrationsState({ webhooksOff: options.off, empty: options.empty });
  renderApp({ path, fetch: integrationsServer(state, sent) });
  return { sent, state };
}

const posted = (sent: SentRequest[], path: string) =>
  sent.filter((request) => request.method === "POST" && request.path === path);

const dialog = () => screen.getByRole("dialog");
const click = (name: string | RegExp, within_: HTMLElement = document.body) => {
  fireEvent.click(within(within_).getByRole("button", { name }));
};

describe("[IN-01] the way to the integrations", () => {
  it("is offered in the settings to administrators of all sites only", async () => {
    renderApp({ path: "/settings", fetch: integrationsServer() });
    expect(await screen.findByRole("link", { name: "Manage API keys and webhooks" })).toBeDefined();
  });

  it.each([
    ["a planner", PLANNER],
    ["an administrator of one site", SITE_ADMIN],
  ])("is neither offered nor opened to %s", async (_, account) => {
    const sent: SentRequest[] = [];
    renderApp({ path: "/settings", fetch: integrationsServer(undefined, sent), account });
    await screen.findByRole("heading", { level: 1, name: "Settings" });
    expect(screen.queryByRole("link", { name: "Manage API keys and webhooks" })).toBeNull();
    renderApp({
      path: "/settings/integrations",
      fetch: integrationsServer(undefined, sent),
      account,
    });
    expect(await screen.findByText("Only for administrators of all sites")).toBeDefined();
    expect(sent.some(({ path }) => path.startsWith("/v1/api-keys"))).toBe(false);
  });
});

describe("[IN-01] API keys", () => {
  it("lists the valid keys with their rights, and the ended ones on demand", async () => {
    open();
    const list = await screen.findByRole("list", { name: "API keys" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]?.textContent).toMatch(/SAP ERP production.*Valid/);
    expect(rows[0]?.textContent).toContain(
      "Read load plans · Compute and change load plans · Create and change load lists",
    );
    expect(rows[1]?.textContent).toMatch(/WMS warehouse 3.*Ends in 5 days.*Never used/);
    fireEvent.click(screen.getByRole("switch", { name: "Show revoked and expired keys (2)" }));
    expect(within(list).getAllByRole("listitem")).toHaveLength(4);
    expect(within(list).getByText("Revoked")).toBeDefined();
    expect(within(list).getByText("Expired")).toBeDefined();
    // An ended key can neither be rotated nor revoked.
    expect(within(list).getAllByRole("button", { name: "Revoke" })).toHaveLength(2);
  });

  it("checks a new key before sending it, then shows it once", async () => {
    const { sent } = open();
    fireEvent.click(await screen.findByRole("button", { name: "Create key" }));
    const form = dialog();
    click("Create key", form);
    expect(await within(form).findByText("Please fill this in.")).toBeDefined();
    expect(within(form).getByText("Choose at least one.")).toBeDefined();
    fireEvent.change(within(form).getByLabelText("System"), { target: { value: "Jürgen's PC" } });
    expect(within(form).getByText(/Name the system, not a person/)).toBeDefined();
    fireEvent.change(within(form).getByLabelText("System"), { target: { value: "Yard TMS" } });
    fireEvent.click(within(form).getByRole("checkbox", { name: "Read load plans" }));
    fireEvent.change(within(form).getByLabelText("Valid for"), { target: { value: "30" } });
    click("Create key", form);

    const shown = await screen.findByRole("dialog", { name: "Key for Yard TMS created" });
    expect(within(shown).getByLabelText<HTMLInputElement>("API key").value).toBe(SECRETS.key);
    expect(posted(sent, "/v1/api-keys")[0]?.body).toEqual({
      name: "Yard TMS",
      scopes: ["plans:read"],
      expires_in_days: 30,
    });
    click("I have stored it", shown);
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    // Gone with the dialog: nothing on the page keeps it.
    expect(screen.queryByDisplayValue(SECRETS.key)).toBeNull();
    expect(document.body.textContent).not.toContain(SECRETS.key);
    expect(await screen.findByText("Yard TMS")).toBeDefined();
  });

  it("rotates a key without overlap: the old one is revoked and leaves the list", async () => {
    const { sent } = open();
    const list = await screen.findByRole("list", { name: "API keys" });
    const row = within(list).getByText("SAP ERP production").closest("li");
    click("Rotate", row ?? undefined);
    const ask = dialog();
    expect(
      within(ask).getByRole("radio", { name: "Up to 1 more day" }).getAttribute("aria-checked"),
    ).toBe("true");
    fireEvent.click(within(ask).getByRole("radio", { name: "Not at all: it stops now" }));
    click("Rotate", ask);
    const shown = await screen.findByRole("dialog", { name: "New key for SAP ERP production" });
    expect(within(shown).getByText(/The old key no longer works/)).toBeDefined();
    expect(posted(sent, `/v1/api-keys/${IDS.erp}/rotate`)[0]?.body).toEqual({ overlap_hours: 0 });
    click("I have stored it", shown);
    await waitFor(() => {
      expect(within(list).getAllByText("SAP ERP production")).toHaveLength(1);
    });
    expect(within(list).getByText("Replacement")).toBeDefined();
  });

  it("rotates a key with overlap: the old one is replaced, revocable but never rotated again", async () => {
    const { sent } = open();
    const list = await screen.findByRole("list", { name: "API keys" });
    click("Rotate", within(list).getByText("SAP ERP production").closest("li") ?? undefined);
    click("Rotate", dialog());
    const shown = await screen.findByRole("dialog", { name: "New key for SAP ERP production" });
    expect(posted(sent, `/v1/api-keys/${IDS.erp}/rotate`)[0]?.body).toEqual({ overlap_hours: 24 });
    // Only its own button closes it: Escape would lose the only copy of the key.
    fireEvent.keyDown(shown, { key: "Escape" });
    expect(screen.getByRole("dialog", { name: "New key for SAP ERP production" })).toBeDefined();
    expect(within(shown).queryByRole("button", { name: "Close" })).toBeNull();
    click("I have stored it", shown);
    const old = await within(list).findByText(/^Replaced, stops in 2[34] hours$/);
    const row = old.closest("li");
    expect(row && within(row).queryByRole("button", { name: "Rotate" })).toBeNull();
    expect(row && within(row).getByRole("button", { name: "Revoke" })).toBeDefined();
  });

  it("revokes a key after a question", async () => {
    const { sent } = open();
    const list = await screen.findByRole("list", { name: "API keys" });
    const row = within(list).getByText("WMS warehouse 3").closest("li");
    click("Revoke", row ?? undefined);
    const ask = screen.getByRole("dialog", { name: "Revoke the key of WMS warehouse 3?" });
    click("Revoke", ask);
    await waitFor(() => {
      expect(within(list).queryByText("WMS warehouse 3")).toBeNull();
    });
    expect(posted(sent, `/v1/api-keys/${IDS.wms}/revoke`)).toHaveLength(1);
    expect(document.activeElement).not.toBe(document.body);
  });

  it("invites to create the first key", async () => {
    open("/settings/integrations", { empty: true });
    expect(await screen.findByText("No API keys yet")).toBeDefined();
    expect(screen.getAllByRole("button", { name: "Create key" })).toHaveLength(1);
  });
});

describe("[IN-01] webhooks", () => {
  it("lists the active webhooks, the disabled ones on demand", async () => {
    open("/settings/integrations?tab=webhooks");
    const list = await screen.findByRole("list", { name: "Webhooks" });
    expect(within(list).getAllByRole("link")).toHaveLength(1);
    expect(within(list).getByText("https://tms.example.com/tlo/events?...")).toBeDefined();
    expect(within(list).getByText(/Plan ready, Loading finished/)).toBeDefined();
    fireEvent.click(screen.getByRole("switch", { name: "Show disabled webhooks (1)" }));
    expect(within(list).getAllByRole("link")).toHaveLength(2);
  });

  it("shows the server's reason for a refused address, then the secret once", async () => {
    const { sent } = open("/settings/integrations?tab=webhooks");
    fireEvent.click(await screen.findByRole("button", { name: "Add webhook" }));
    const form = dialog();
    fireEvent.change(within(form).getByLabelText("System"), { target: { value: "Yard TMS" } });
    fireEvent.change(within(form).getByLabelText("Address"), {
      target: { value: "yard.example.com" },
    });
    fireEvent.click(within(form).getByRole("checkbox", { name: "Loading finished" }));
    click("Add webhook", form);
    expect(
      await within(form).findByText("Enter an address that starts with https://"),
    ).toBeDefined();
    // The server's rules decide the rest, and its reason is shown as it gave it.
    fireEvent.change(within(form).getByLabelText("Address"), {
      target: { value: "http://yard.example.com" },
    });
    click("Add webhook", form);
    expect(await within(form).findByText("the address must use https")).toBeDefined();
    fireEvent.change(within(form).getByLabelText("Address"), {
      target: { value: "https://localhost/hook" },
    });
    click("Add webhook", form);
    expect(await within(form).findByText("the host must be a public name")).toBeDefined();
    expect(within(form).getByText("Not done: the server refused it")).toBeDefined();
    expect(within(form).getByText("The server says:")).toBeDefined();
    fireEvent.change(within(form).getByLabelText("Address"), {
      target: { value: "https://yard.example.com/hook" },
    });
    click("Add webhook", form);
    const shown = await screen.findByRole("dialog", { name: "Webhook Yard TMS added" });
    expect(within(shown).getByLabelText<HTMLInputElement>("Signing secret").value).toBe(
      SECRETS.webhook,
    );
    expect(posted(sent, "/v1/webhooks").at(-1)?.body).toEqual({
      label: "Yard TMS",
      url: "https://yard.example.com/hook",
      events: ["loading.finished"],
    });
  });

  it("tells a busy server from one without a signing key", async () => {
    const busy = integrationsServer();
    renderApp({
      path: "/settings/integrations?tab=webhooks",
      fetch: async (input) => {
        const request = input instanceof Request ? input : new Request(String(input));
        return new URL(request.url).pathname === "/v1/webhooks"
          ? new Response(
              JSON.stringify({
                error: { code: "service_unavailable", message: "too many requests at once" },
              }),
              { status: 503, headers: { "Content-Type": "application/json" } },
            )
          : busy(request);
      },
    });
    expect(await screen.findByRole("button", { name: "Try again" })).toBeDefined();
    expect(screen.queryByText("Webhooks are not set up on this server")).toBeNull();
  });

  it("says when the server has no signing key", async () => {
    open("/settings/integrations?tab=webhooks", { off: true });
    expect(await screen.findByText("Webhooks are not set up on this server")).toBeDefined();
  });
});

describe("[IN-01] one webhook and its delivery log", () => {
  const page = `/settings/integrations/webhooks/${IDS.tms}`;

  it("shows the log in words, and sends a given-up event again", async () => {
    const { sent } = open(page);
    expect(await screen.findByRole("heading", { level: 1, name: "TMS production" })).toBeDefined();
    const log = await screen.findByRole("table");
    const rows = within(log).getAllByRole("row").slice(1);
    expect(rows.map((row) => within(row).getAllByRole("cell")[1]?.textContent)).toEqual([
      "Retrying",
      "Given up",
      "Delivered",
    ]);
    expect(rows[0]?.textContent).toContain("No answer in time");
    // The receiver's own status stays beside the reason.
    expect(rows[1]?.textContent).toContain("HTTP 500 · Attempts used up");
    expect(rows[2]?.textContent).toContain("HTTP 204");
    // A pending delivery is still being tried: no second copy of it.
    const [pendingRow] = rows;
    expect(pendingRow && within(pendingRow).queryByRole("button")).toBeNull();
    click("Send again: Loading finished, Dec 20, 2026, 10:42 AM", rows[1]);
    expect(await screen.findByText(/Queued again/)).toBeDefined();
    expect(posted(sent, `/v1/webhooks/deliveries/${IDS.dead}/resend`)).toHaveLength(1);
    await waitFor(() => {
      expect(within(screen.getByRole("table")).getAllByRole("row")).toHaveLength(5);
    });
  });

  it("gives a new secret after a question", async () => {
    const { sent } = open(page);
    await screen.findByRole("heading", { level: 1, name: "TMS production" });
    click("New secret");
    click("New secret", screen.getByRole("dialog", { name: "Give TMS production a new secret?" }));
    const shown = await screen.findByRole("dialog", { name: "New secret for TMS production" });
    expect(within(shown).getByLabelText<HTMLInputElement>("Signing secret").value).toBe(
      SECRETS.webhook,
    );
    expect(posted(sent, `/v1/webhooks/${IDS.tms}/rotate-secret`)).toHaveLength(1);
  });

  it("disables it for good after a question", async () => {
    const { sent } = open(page);
    await screen.findByRole("heading", { level: 1, name: "TMS production" });
    click("Disable");
    click("Disable", screen.getByRole("dialog", { name: "Disable TMS production?" }));
    expect(await screen.findByText(/This webhook is disabled/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Disable" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Send again/ })).toBeNull();
    expect(posted(sent, `/v1/webhooks/${IDS.tms}/disable`)).toHaveLength(1);
  });

  it("says that an unknown webhook does not exist", async () => {
    open("/settings/integrations/webhooks/00000000-0000-4000-8000-000000000000");
    expect(await screen.findByText("No such webhook")).toBeDefined();
    expect(screen.getByRole("link", { name: "Back to the webhooks" })).toBeDefined();
  });
});

describe("[IN-01] states of a key", () => {
  const NOW = Date.parse("2026-12-26T12:00:00Z");
  const key = (patch: Partial<StoredKey>): StoredKey => ({
    id: IDS.erp,
    name: "ERP",
    scopes: ["plans:read"],
    created_at: "2026-10-01T00:00:00Z",
    expires_at: "2027-03-01T00:00:00Z",
    revoked_at: null,
    last_used_at: null,
    rotated_from: null,
    ...patch,
  });

  it("names every state, a rotated key ending at its overlap included", () => {
    expect(keyState(key({}), NOW)).toBe("active");
    const soon = new Date(NOW + SOON_DAYS * 86_400_000).toISOString();
    expect(keyState(key({ expires_at: soon }), NOW)).toBe("endingSoon");
    expect(keyState(key({ expires_at: "2026-12-26T12:00:00Z" }), NOW)).toBe("expired");
    expect(keyState(key({ revoked_at: "2026-12-01T00:00:00Z" }), NOW)).toBe("revoked");
    expect(keyState(key({}), NOW, true)).toBe("replaced");
    // An unreadable expiry is never shown as valid.
    expect(keyState(key({ expires_at: "soon" }), NOW)).toBe("expired");
    // The server's clock decides: a key it revoked a moment "later" than this device's clock is
    // revoked all the same.
    expect(keyState(key({ revoked_at: "2026-12-26T12:00:01Z" }), NOW)).toBe("revoked");
  });

  it("formats points in time in the user's language", () => {
    const iso = "2026-12-26T14:05:00Z";
    expect(formatDate(iso, "en", "UTC")).toBe("Dec 26, 2026");
    expect(formatDate(iso, "de", "UTC")).toBe("26.12.2026");
    expect(formatDateTime(iso, "fr", "UTC")).toMatch(/26 déc\. 2026.*14:05/);
  });
});
