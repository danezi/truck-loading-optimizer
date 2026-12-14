import { describe, expect, it } from "vitest";

import { createApiClient } from "./client";

function recorder() {
  const requests: Request[] = [];
  const fetch: typeof globalThis.fetch = (input) => {
    requests.push(input as Request);
    return Promise.resolve(
      new Response(JSON.stringify({ status: "ok", version: "1.2.3", components: ["engine"] }), {
        headers: { "Content-Type": "application/json" },
      }),
    );
  };
  return { requests, fetch };
}

describe("API client", () => {
  it("calls typed paths under the base URL with the session token", async () => {
    const { requests, fetch } = recorder();
    const api = createApiClient({ baseUrl: "http://api.test", token: () => "secret", fetch });
    const { data } = await api.GET("/health");
    expect(data?.version).toBe("1.2.3");
    const request = requests[0];
    expect(request?.url).toBe("http://api.test/health");
    expect(request?.headers.get("Authorization")).toBe("Bearer secret");
  });

  // A server that answers only when the request is aborted, with the abort reason.
  const hanging: typeof globalThis.fetch = (input) =>
    new Promise((_, reject) => {
      const { signal } = input as Request;
      if (signal.aborted) {
        reject(signal.reason as Error);
      }
      signal.addEventListener("abort", () => {
        reject(signal.reason as Error);
      });
    });

  it("gives up on a server that does not answer (CLAUDE.md 2.5: timeouts)", async () => {
    const api = createApiClient({ baseUrl: "http://api.test", fetch: hanging, timeoutMs: 20 });
    await expect(api.GET("/health")).rejects.toMatchObject({ name: "TimeoutError" });
  });

  it("still lets the caller cancel a request", async () => {
    const api = createApiClient({ baseUrl: "http://api.test", fetch: hanging });
    const controller = new AbortController();
    const pending = api.GET("/health", { signal: controller.signal });
    controller.abort();
    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  });

  it("sends no Authorization header when signed out", async () => {
    const { requests, fetch } = recorder();
    const api = createApiClient({ baseUrl: "http://api.test", token: () => null, fetch });
    await api.GET("/health");
    expect(requests[0]?.headers.has("Authorization")).toBe(false);
  });
});
