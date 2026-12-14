import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { renderApp } from "../test/render";

const offline: typeof globalThis.fetch = () => Promise.reject(new TypeError("network down"));

describe("app shell", () => {
  it("shows the plans page, the server status and the decision-support notice", async () => {
    renderApp();
    expect(screen.getByRole("heading", { level: 1, name: "Load plans" })).toBeDefined();
    expect(screen.getByText(/must check and approve every plan/)).toBeDefined();
    expect(await screen.findByText("Server connected (version 9.9.9)")).toBeDefined();
    expect(document.title).toBe("Load plans · Truck Loading Optimizer");
  });

  it("keeps working when the server is unavailable (degraded mode)", async () => {
    renderApp({ fetch: offline });
    const status = await screen.findByRole("status");
    await waitFor(
      () => {
        expect(status.textContent).toContain("Server unavailable");
      },
      { timeout: 5000 },
    );
    expect(status.textContent).toContain("needs a connection");
    expect(screen.getByRole("heading", { level: 1, name: "Load plans" })).toBeDefined();
  });

  it("answers an unknown address with a way back", () => {
    renderApp({ path: "/nowhere" });
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeDefined();
    expect(document.title).toBe("Page not found · Truck Loading Optimizer");
    expect(screen.getByRole("link", { name: "Back to the load plans" }).getAttribute("href")).toBe(
      "/",
    );
  });
});

describe("[ER-03] settings", () => {
  it("switches the language of the whole interface and the document", async () => {
    renderApp({ path: "/settings" });
    fireEvent.change(screen.getByLabelText("Language"), { target: { value: "de" } });
    expect(await screen.findByRole("heading", { level: 1, name: "Einstellungen" })).toBeDefined();
    expect(screen.getByRole("link", { name: "Ladepläne" })).toBeDefined();
    expect(document.documentElement.lang).toBe("de");
    expect(document.title).toBe("Einstellungen · Truck Loading Optimizer");
  });

  it("switches between metric and imperial units", () => {
    const { services } = renderApp({ path: "/settings", language: "en" });
    expect(screen.getByText("Example: 120 cm, 1,200 kg")).toBeDefined();
    fireEvent.click(screen.getByLabelText("Imperial (in, lb)"));
    expect(services.preferences.getState().units).toBe("imperial");
    expect(screen.getByText("Example: 47.2 in, 2,645.5 lb")).toBeDefined();
  });

  it("applies the dark theme to the document", () => {
    renderApp({ path: "/settings" });
    fireEvent.click(screen.getByLabelText("Dark"));
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    fireEvent.click(screen.getByLabelText("Light"));
    expect(document.documentElement.classList.contains("dark")).toBe(false);
  });
});
