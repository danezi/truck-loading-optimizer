import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ADMIN } from "../test/account";
import { dataServer, problem, type Answers, type SentRequest } from "../test/data-server";
import { json } from "../test/plans";
import { renderApp } from "../test/render";
import { leaveTo } from "./leave";
import {
  challengeOf,
  newVerifier,
  PENDING_KEY,
  PENDING_MS,
  safeReturn,
  takePending,
  type PendingLogin,
} from "./sso";

vi.mock("./leave", () => ({ leaveTo: vi.fn() }));

const PROVIDER = "https://idp.example.com/realms/acme/auth?client_id=tlo-web";
const STATE = `${ADMIN.company}.random-state`;
const me = () => json({ user_id: ADMIN.userId, tenant_id: ADMIN.company, roles: ADMIN.roles });
const SSO: Answers = {
  "POST /v1/auth/sso/start": () =>
    json({ authorization_url: PROVIDER, state: STATE, expires_at: "2026-12-27T10:10:00Z" }),
  "POST /v1/auth/sso/callback": () =>
    json({ token: "token-sso", expires_at: "2026-12-27T18:00:00Z", user_id: ADMIN.userId }),
  "GET /v1/auth/me": () => me(),
};

function keep(pending: Partial<PendingLogin> = {}) {
  const entry: PendingLogin = {
    state: STATE,
    verifier: "v".repeat(43),
    returnTo: "/lists",
    startedAt: Date.now(),
    ...pending,
  };
  sessionStorage.setItem(PENDING_KEY, JSON.stringify(entry));
}

function callback(query: string, answers: Answers = SSO, sent: SentRequest[] = []) {
  return renderApp({
    path: `/auth/callback?${query}`,
    account: null,
    fetch: dataServer(answers, sent),
  });
}

beforeEach(() => {
  sessionStorage.clear();
  vi.mocked(leaveTo).mockClear();
});
afterEach(() => {
  sessionStorage.clear();
});

describe("[IN-10] starting a company sign-in", () => {
  it("asks for the company number before anything is sent", () => {
    const sent: SentRequest[] = [];
    renderApp({ account: null, fetch: dataServer(SSO, sent) });
    fireEvent.click(screen.getByRole("button", { name: "Sign in with your company account" }));
    // The error belongs to the company field, which gets the focus.
    const company = screen.getByLabelText("Company number");
    expect(company.getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(company);
    expect(screen.getByText("Enter your company number first")).toBeDefined();
    expect(sent.some(({ path }) => path.startsWith("/v1/auth/sso"))).toBe(false);
    fireEvent.change(company, { target: { value: "1" } });
    expect(screen.queryByText("Enter your company number first")).toBeNull();
  });

  it("shows the provider's address and leaves only when asked [T34]", async () => {
    renderApp({ account: null, fetch: dataServer(SSO) });
    fireEvent.change(screen.getByLabelText("Company number"), {
      target: { value: ADMIN.company },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in with your company account" }));
    const host = await screen.findByText("idp.example.com");
    // The focus is on the address (read first), not on Continue (a second Enter cannot leave).
    // Focus moves after the dialog opens: wait for it (a fixed check was flaky under load).
    await waitFor(() => {
      expect(document.activeElement?.textContent).toBe("You will continue at idp.example.com");
    });
    expect(host.className).toContain("font-mono");
    expect(leaveTo).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    const button = screen.getByRole("button", { name: "Sign in with your company account" });
    await waitFor(() => {
      expect(document.activeElement).toBe(button);
    });
    fireEvent.click(button);
    await screen.findByText("idp.example.com");
    fireEvent.keyDown(screen.getByRole("button", { name: "Continue" }), { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByText("idp.example.com")).toBeNull();
    });
    expect(leaveTo).not.toHaveBeenCalled();
  });

  it("starts afresh when the address check stayed open too long", async () => {
    const sent: SentRequest[] = [];
    renderApp({ account: null, fetch: dataServer(SSO, sent) });
    fireEvent.change(screen.getByLabelText("Company number"), {
      target: { value: ADMIN.company },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in with your company account" }));
    const continued = await screen.findByRole("button", { name: "Continue" });
    const now = vi.spyOn(Date, "now").mockReturnValue(Date.now() + PENDING_MS + 1);
    try {
      fireEvent.click(continued);
    } finally {
      now.mockRestore();
    }
    expect(leaveTo).not.toHaveBeenCalled();
    await waitFor(() => {
      expect(sent.filter(({ path }) => path === "/v1/auth/sso/start")).toHaveLength(2);
    });
  });

  it("does not leave when this browser cannot keep the login", async () => {
    const blocked = vi.spyOn(window, "sessionStorage", "get").mockImplementation(() => {
      throw new DOMException("blocked", "SecurityError");
    });
    const sent: SentRequest[] = [];
    try {
      renderApp({ account: null, fetch: dataServer(SSO, sent) });
      fireEvent.change(screen.getByLabelText("Company number"), {
        target: { value: ADMIN.company },
      });
      fireEvent.click(screen.getByRole("button", { name: "Sign in with your company account" }));
      expect(await screen.findByText(/This browser blocks site storage/)).toBeDefined();
    } finally {
      blocked.mockRestore();
    }
    expect(sent.some(({ path }) => path === "/v1/auth/sso/start")).toBe(false);
    expect(leaveTo).not.toHaveBeenCalled();
  });

  it("keeps the PKCE verifier in this tab and leaves for the provider", async () => {
    const sent: SentRequest[] = [];
    renderApp({ path: "/lists", account: null, fetch: dataServer(SSO, sent) });
    fireEvent.change(screen.getByLabelText("Company number"), {
      target: { value: ADMIN.company },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in with your company account" }));
    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
    expect(leaveTo).toHaveBeenCalledWith(PROVIDER);
    const body = sent.find(({ path }) => path === "/v1/auth/sso/start")?.body as {
      tenant: string;
      code_challenge: string;
    };
    const pending = JSON.parse(sessionStorage.getItem(PENDING_KEY) ?? "{}") as PendingLogin;
    expect(body.tenant).toBe(ADMIN.company);
    expect(pending).toMatchObject({ state: STATE, returnTo: "/lists" });
    // The server gets only the challenge; the verifier never leaves the tab before the callback.
    expect(body.code_challenge).toBe(await challengeOf(pending.verifier));
    expect(JSON.stringify(sent)).not.toContain(pending.verifier);
    expect(localStorage.getItem(PENDING_KEY)).toBeNull();
  });

  it.each([
    [404, /Your company has not set up company sign-in/],
    [503, /Company sign-in is not available right now/],
    [429, /Too many attempts/],
  ])("says why after a %i answer", async (status, text) => {
    renderApp({
      account: null,
      fetch: dataServer({ ...SSO, "POST /v1/auth/sso/start": () => problem(status) }),
    });
    fireEvent.change(screen.getByLabelText("Company number"), {
      target: { value: ADMIN.company },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in with your company account" }));
    expect(await screen.findByText(text)).toBeDefined();
    expect(leaveTo).not.toHaveBeenCalled();
    expect(sessionStorage.getItem(PENDING_KEY)).toBeNull();
  });
});

describe("[IN-10] coming back from the provider", () => {
  it("finishes the sign-in, forgets the code and goes where the user was", async () => {
    keep();
    const sent: SentRequest[] = [];
    const { router, services } = callback(
      `code=c-1&state=${STATE}&iss=${encodeURIComponent("https://idp.example.com")}`,
      SSO,
      sent,
    );
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/lists");
    });
    expect(sent.find(({ path }) => path === "/v1/auth/sso/callback")?.body).toEqual({
      state: STATE,
      code: "c-1",
      code_verifier: "v".repeat(43),
      iss: "https://idp.example.com",
    });
    expect(services.session.getState()).toMatchObject({
      status: "signedIn",
      token: "token-sso",
      account: { userId: ADMIN.userId, sso: true, login: "" },
    });
    expect(router.state.location.search).toBe("");
    expect(sessionStorage.getItem(PENDING_KEY)).toBeNull();
    expect(sent.filter(({ path }) => path === "/v1/auth/sso/callback")).toHaveLength(1);
  });

  it("refuses a state this tab did not start, without asking the server", async () => {
    keep({ state: "another-state" });
    const sent: SentRequest[] = [];
    callback(`code=c-1&state=${STATE}`, SSO, sent);
    expect(await screen.findByText("This sign-in link cannot be used")).toBeDefined();
    expect(sent.some(({ path }) => path === "/v1/auth/sso/callback")).toBe(false);
    expect(sessionStorage.getItem(PENDING_KEY)).toBeNull();
    expect(screen.getByRole("link", { name: "Back to sign-in" })).toBeDefined();
  });

  it.each([
    ["error=access_denied", "Sign-in cancelled"],
    ["error=denied", "Your company's login service refused the sign-in"],
    ["error=server_error", "The server could not sign you in"],
    ["error=invalid", "The sign-in could not be completed"],
    ["error=busy", "The server is busy"],
    ["state=only", "This sign-in link cannot be used"],
  ])("explains %s", async (query, text) => {
    keep();
    callback(query);
    expect(await screen.findByText(text)).toBeDefined();
    expect(sessionStorage.getItem(PENDING_KEY)).toBeNull(); // nothing left to complete
  });

  it("starts a new sign-in after a passing problem", async () => {
    keep();
    localStorage.setItem("tlo.company", ADMIN.company);
    try {
      callback(`code=c&state=${STATE}`, {
        ...SSO,
        "POST /v1/auth/sso/callback": () => problem(503),
      });
      fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
      // The provider may have changed since: its address is shown again before leaving.
      fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
      expect(leaveTo).toHaveBeenCalledWith(PROVIDER);
    } finally {
      localStorage.removeItem("tlo.company");
    }
  });

  it.each([
    [403, "Your account has no access to TLO yet"],
    [401, "The sign-in could not be completed"],
    [503, "The server is busy"],
    [500, "The server could not sign you in"],
  ])("says why after a %i answer", async (status, text) => {
    keep();
    const { services } = callback(`code=c&state=${STATE}`, {
      ...SSO,
      "POST /v1/auth/sso/callback": () => problem(status),
    });
    expect(await screen.findByText(text)).toBeDefined();
    expect(services.session.getState().status).toBe("signedOut");
  });
});

describe("[SE-02] the pending login", () => {
  it("is used once, only for its own state and only while it is fresh", () => {
    keep();
    expect(takePending(STATE)?.verifier).toBe("v".repeat(43));
    expect(takePending(STATE)).toBeNull();
    keep();
    expect(takePending("other")).toBeNull();
    expect(sessionStorage.getItem(PENDING_KEY)).toBeNull();
    keep({ startedAt: Date.now() - PENDING_MS - 1 });
    expect(takePending(STATE)).toBeNull();
    sessionStorage.setItem(PENDING_KEY, "{not json");
    expect(takePending(STATE)).toBeNull();
    sessionStorage.setItem(PENDING_KEY, "null");
    expect(takePending(STATE)).toBeNull();
  });

  it("returns only to paths of this app", () => {
    expect(safeReturn("/lists?tab=2")).toBe("/lists?tab=2");
    for (const outside of [
      "//evil.example.com",
      "/\\evil.example.com",
      "https://evil.example.com",
      "javascript:alert(1)",
      "",
      null,
      "/auth/callback?code=x",
    ]) {
      expect(safeReturn(outside)).toBe("/");
    }
  });

  it("makes RFC 7636 verifiers and S256 challenges", async () => {
    const verifier = newVerifier();
    expect(verifier).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(newVerifier()).not.toBe(verifier);
    // The example of RFC 7636 appendix B.
    expect(await challengeOf("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")).toBe(
      "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
    );
  });
});
