import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { COMPANY_KEY, createSession } from "../stores/session";
import { ADMIN, DOCK } from "../test/account";
import { dataServer, problem, type Answers, type SentRequest } from "../test/data-server";
import { json } from "../test/plans";
import { renderApp } from "../test/render";

const me = (account = ADMIN) =>
  json({ user_id: account.userId, tenant_id: account.company, roles: account.roles });
const SIGNS_IN: Answers = {
  "POST /v1/auth/login": () => json({ token: "token-2", expires_at: "x", user_id: ADMIN.userId }),
  "GET /v1/auth/me": () => me(),
  "POST /v1/auth/logout": () => new Response(null, { status: 204 }),
};

const type = (label: string | RegExp, value: string) => {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
};
function signIn(login = "admin") {
  type("Company number", ADMIN.company);
  type("User name", login);
  type("Password", "correct horse battery staple");
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("[SE-02] signing in", () => {
  it("asks for the sign-in at the address that was opened, then shows that page", async () => {
    const sent: SentRequest[] = [];
    const { router } = renderApp({
      path: "/lists",
      account: null,
      fetch: dataServer(SIGNS_IN, sent),
    });
    expect(screen.getByRole("heading", { level: 1, name: "Sign in" })).toBeDefined();
    expect(screen.queryByRole("link", { name: "Fleet" })).toBeNull();
    signIn();
    expect(await screen.findByRole("link", { name: /Tour 118/ })).toBeDefined();
    expect(router.state.location.pathname).toBe("/lists");
    expect(sent.find(({ path }) => path === "/v1/auth/login")?.body).toEqual({
      tenant: ADMIN.company,
      login: "admin",
      password: "correct horse battery staple",
    });
    expect(sent.find(({ path }) => path === "/v1/load-lists")?.token).toBe("Bearer token-2");
  });

  it("remembers the company, never the token, the name or the password", async () => {
    renderApp({ path: "/lists", account: null, fetch: dataServer(SIGNS_IN) });
    signIn();
    await screen.findByRole("link", { name: /Tour 118/ });
    expect(localStorage.getItem(COMPANY_KEY)).toBe(ADMIN.company);
    const stored = [localStorage, sessionStorage].flatMap((storage) =>
      Object.values<string>(storage),
    );
    expect(stored.join()).not.toMatch(/token-2|correct horse|admin/);
  });

  it("finds a mistyped company number before the server counts an attempt", () => {
    const sent: SentRequest[] = [];
    renderApp({ account: null, fetch: dataServer(SIGNS_IN, sent) });
    type("Company number", "123");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(screen.getByText(/A company number has 32 digits/)).toBeDefined();
    expect(document.activeElement).toBe(screen.getByLabelText("Company number"));
    expect(sent.some(({ path }) => path === "/v1/auth/login")).toBe(false);
  });

  it.each([
    [401, "Company number, user name or password is wrong"],
    [429, /Too many attempts/],
    [503, /The server is busy/],
    [500, /The server could not sign you in/],
  ])("says why after a %i answer", async (status, text) => {
    const answers = { ...SIGNS_IN, "POST /v1/auth/login": () => problem(status) };
    renderApp({ account: null, fetch: dataServer(answers) });
    signIn();
    expect(await screen.findByText(text)).toBeDefined();
  });

  it("says when there is no connection", async () => {
    renderApp({ account: null, fetch: () => Promise.reject(new TypeError("network down")) });
    signIn();
    expect(await screen.findByText(/No connection to the server. Check/)).toBeDefined();
  });
});

describe("[SE-02] end of a session", () => {
  // Opens a new list, types a name, and lets the server refuse the token on saving.
  async function endWhileEditing(next = ADMIN) {
    let valid = false;
    const { services } = renderApp({
      path: "/articles/new",
      fetch: dataServer({
        ...SIGNS_IN,
        "GET /v1/auth/me": () => {
          valid = true;
          return me(next);
        },
        "POST /v1/articles": () => (valid ? undefined : problem(401)),
      }),
    });
    type("Name", "Cable drum");
    type("Article number", "CD-1");
    for (const [field, value] of Object.entries({ Length: 80, Width: 80, Height: 60 })) {
      type(field, String(value));
    }
    type("Weight", "145");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText("Your session has ended");
    expect(services.session.getState().token).toBeNull();
    return services;
  }

  it("keeps what was typed for the same user", async () => {
    await endWhileEditing();
    expect(screen.getByLabelText<HTMLInputElement>("User name").value).toBe("admin");
    type("Password", "correct horse battery staple");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByDisplayValue("Cable drum")).toBeDefined();
    expect(screen.getByText(/your session had ended. Save again now/)).toBeDefined();
  });

  it("shows another user nothing of it", async () => {
    await endWhileEditing(DOCK);
    type("User name", "dock");
    type("Password", "correct horse battery staple");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText(/Your role may read this/)).toBeDefined();
    expect(screen.queryByDisplayValue("Cable drum")).toBeNull();
  });

  it("is not ended by a late answer to an older token", () => {
    const session = createSession();
    session.getState().start("new", ADMIN);
    session.getState().expire("old");
    expect(session.getState().status).toBe("signedIn");
    session.getState().expire("new");
    expect(session.getState()).toMatchObject({ status: "expired", token: null, account: ADMIN });
  });

  it("signs out on this device and on the server", async () => {
    const sent: SentRequest[] = [];
    const { services, queryClient } = renderApp({ path: "/lists", fetch: dataServer({}, sent) });
    await screen.findByRole("link", { name: /Tour 118/ });
    fireEvent.click(screen.getByRole("link", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeDefined();
    expect(services.session.getState()).toMatchObject({ token: null, account: null });
    expect(queryClient.getQueryCache().find({ queryKey: ["lists", "list"] })).toBeUndefined();
    await waitFor(() => {
      const logout = sent.find(({ path }) => path === "/v1/auth/logout");
      expect(logout?.token).toBe("Bearer token-1");
    });
  });
});
