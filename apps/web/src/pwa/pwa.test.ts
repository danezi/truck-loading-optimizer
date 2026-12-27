import { afterEach, describe, expect, it, vi } from "vitest";

import { digestOf, networkFirst, routeOf, staleCaches } from "./policy";
import { registerServiceWorker } from "./register";

const ORIGIN = "https://tlo.example";
const SHELL = new Set(["/index.html", "/assets/index-abc.js", "/theme-init.js"]);
const get = (path: string, mode = "cors") => ({ method: "GET", url: `${ORIGIN}${path}`, mode });

describe("[NF-04] what the service worker answers from its cache", () => {
  it("never caches the API: plans and accounts stay in memory (ADR-0038)", () => {
    expect(routeOf(get("/api/v1/plans/1"), ORIGIN, SHELL)).toBe("network");
    expect(routeOf(get("/api"), ORIGIN, SHELL)).toBe("network");
    // As the web server reads the path: decoded, any case.
    expect(routeOf(get("/%61pi/v1/plans/1"), ORIGIN, SHELL)).toBe("network");
    expect(routeOf(get("/API/v1/plans/1"), ORIGIN, SHELL)).toBe("network");
    // Even an address of the API opened as a page goes to the network.
    expect(routeOf(get("/api/v1/plans/1", "navigate"), ORIGIN, SHELL)).toBe("network");
    // A SAML provider's form posts its answer to the API as a page (ADR-0055): never the app.
    const answer = { ...get("/api/v1/auth/saml/acs/7d0e", "navigate"), method: "POST" };
    expect(routeOf(answer, ORIGIN, SHELL)).toBe("network");
  });

  it("serves the app's files from the cache and its pages with a fallback", () => {
    expect(routeOf(get("/assets/index-abc.js"), ORIGIN, SHELL)).toBe("shell");
    expect(routeOf(get("/plans/1/dock", "navigate"), ORIGIN, SHELL)).toBe("page");
    expect(routeOf(get("/", "navigate"), ORIGIN, SHELL)).toBe("page");
    // A chunk of the previous version, for a page still open on it.
    expect(routeOf(get("/assets/Scene-old.js"), ORIGIN, SHELL)).toBe("kept");
  });

  it("leaves everything else to the network", () => {
    expect(routeOf(get("/elsewhere.js"), ORIGIN, SHELL)).toBe("network");
    expect(routeOf(get("/.well-known/security.txt", "navigate"), ORIGIN, SHELL)).toBe("network");
    expect(routeOf(get("/%E0%A4%A"), ORIGIN, SHELL)).toBe("network");
    expect(routeOf({ ...get("/assets/index-abc.js"), method: "POST" }, ORIGIN, SHELL)).toBe(
      "network",
    );
    const elsewhere = {
      method: "GET",
      url: "https://cdn.example/assets/index-abc.js",
      mode: "cors",
    };
    expect(routeOf(elsewhere, ORIGIN, SHELL)).toBe("network");
  });

  it("deletes the app's older caches but the newest of them, and no other cache", () => {
    const names = ["tlo-shell-a", "other", "tlo-shell-b", "tlo-shell-c"];
    expect(staleCaches(names, "tlo-shell-c")).toEqual(["tlo-shell-a"]);
    expect(staleCaches(["tlo-shell-a", "tlo-shell-b"], "tlo-shell-b")).toEqual([]);
  });

  it("knows a file by its SHA-256 digest", async () => {
    const abc = new TextEncoder().encode("abc");
    expect(await digestOf(abc.buffer)).toBe(
      "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    );
  });
});

describe("[NF-04] a page from the network, or the cached app", () => {
  afterEach(() => {
    vi.useRealTimers();
  });
  const page = new Response("network");
  const copy = new Response("copy");

  it("takes the network's page when it answers in time", async () => {
    const cached = vi.fn(() => Promise.resolve(copy));
    expect(await networkFirst(() => Promise.resolve(page), cached, 5000)).toBe(page);
    expect(cached).not.toHaveBeenCalled();
  });

  it("takes the cached app when the network fails, and fails without one", async () => {
    const down = () => Promise.reject(new TypeError("Failed to fetch"));
    expect(await networkFirst(down, () => Promise.resolve(copy), 5000)).toBe(copy);
    await expect(networkFirst(down, () => Promise.resolve(undefined), 5000)).rejects.toThrow(
      "Failed to fetch",
    );
  });

  it("never hides another error behind the cached app", async () => {
    const broken = () => Promise.reject(new RangeError("bug"));
    await expect(networkFirst(broken, () => Promise.resolve(copy), 5000)).rejects.toThrow("bug");
  });

  it("takes the cached app when the network is too slow, else waits for the network", async () => {
    vi.useFakeTimers();
    let answer: (response: Response) => void = () => undefined;
    const slow = () =>
      new Promise<Response>((resolve) => {
        answer = resolve;
      });
    const withCopy = networkFirst(slow, () => Promise.resolve(copy), 5000);
    await vi.advanceTimersByTimeAsync(5000);
    expect(await withCopy).toBe(copy);
    const withoutCopy = networkFirst(slow, () => Promise.resolve(undefined), 5000);
    await vi.advanceTimersByTimeAsync(5000);
    answer(page);
    expect(await withoutCopy).toBe(page);
  });
});

describe("[NF-04] registering the service worker", () => {
  it("registers at the root, asking the server for sw.js itself on every visit", () => {
    const register = vi.fn(() => Promise.resolve({} as ServiceWorkerRegistration));
    const container = { register } as unknown as ServiceWorkerContainer;
    expect(registerServiceWorker(container)).toBe(true);
    expect(register).toHaveBeenCalledWith("/sw.js", { scope: "/", updateViaCache: "none" });
  });

  it("works without one, and reports a failed registration without breaking the app", async () => {
    expect(registerServiceWorker(undefined)).toBe(false);
    const failure = new Error("blocked");
    const container = {
      register: () => Promise.reject(failure),
    } as unknown as ServiceWorkerContainer;
    const log = vi.fn();
    registerServiceWorker(container, log);
    await vi.waitFor(() => {
      expect(log).toHaveBeenCalledWith(expect.stringContaining("offline"), failure);
    });
  });
});
