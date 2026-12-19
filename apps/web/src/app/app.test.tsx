import { act, fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { healthyFetch, renderApp } from "../test/render";

const offline: typeof globalThis.fetch = () => Promise.reject(new TypeError("network down"));

describe("app shell", () => {
  it("shows the plans page, the server status and the decision-support notice", async () => {
    renderApp();
    expect(screen.getByRole("heading", { level: 1, name: "Load plans" })).toBeDefined();
    expect(screen.getByText(/must check and approve every plan/)).toBeDefined();
    expect(await screen.findByText("Server connected (version 9.9.9)")).toBeDefined();
    expect(document.title).toBe("Load plans · Truck Loading Optimizer");
    expect(await screen.findByText("No load plan yet")).toBeDefined();
  });

  it("keeps working when the server is unavailable (degraded mode)", async () => {
    renderApp({ fetch: offline });
    const status = await screen.findByText("Server unavailable", {}, { timeout: 5000 });
    expect(status.closest("[role=status]")?.textContent).toContain("needs a connection");
    expect(screen.getByRole("heading", { level: 1, name: "Load plans" })).toBeDefined();
  });

  it("[NF-04] says when the device has no network, and stops saying it when it is back", async () => {
    renderApp();
    expect(await screen.findByText("Server connected (version 9.9.9)")).toBeDefined();
    const onLine = vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    try {
      act(() => {
        window.dispatchEvent(new Event("offline"));
      });
      const status = screen.getByText("No network").closest("[role=status]");
      expect(status?.textContent).toContain("You can keep following the loaded steps");
      onLine.mockReturnValue(true);
      act(() => {
        window.dispatchEvent(new Event("online"));
      });
      expect(screen.queryByText("No network")).toBeNull();
    } finally {
      // Never left behind for the next test, also when an assertion fails.
      onLine.mockRestore();
    }
  });

  it("[NF-04] tells before anyone types that signing in needs the network", async () => {
    const onLine = vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    try {
      renderApp({ account: null });
      expect(
        await screen.findByText("Signing in needs the network. This page reconnects by itself."),
      ).toBeDefined();
      // The button stays: the alert says why it will fail, a dead button would not.
      expect(screen.getByRole("button", { name: "Sign in" }).hasAttribute("disabled")).toBe(false);
    } finally {
      onLine.mockRestore();
    }
  });

  it("never calls the server connected while a page has no connection, and the other way round", async () => {
    let reachable = true;
    const { queryClient } = renderApp({
      fetch: (...request) => (reachable ? healthyFetch(...request) : offline(...request)),
    });
    await screen.findByText("Server connected (version 9.9.9)");
    reachable = false;
    void queryClient.refetchQueries({ queryKey: ["plans"] });
    await screen.findByText("Server unavailable", {}, { timeout: 8000 });
    reachable = true;
    void queryClient.refetchQueries({ queryKey: ["plans"] });
    await screen.findByText("Server connected (version 9.9.9)", {}, { timeout: 8000 });
  }, 20_000);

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
