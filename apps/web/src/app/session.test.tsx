import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { COMPANY_KEY, createSession } from "../stores/session";
import { ADMIN, DOCK } from "../test/account";
import { DATA, dataServer, problem, type Answers, type SentRequest } from "../test/data-server";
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

  it("discards it for somebody else, also from the form alone", async () => {
    const services = await endWhileEditing();
    fireEvent.click(screen.getByRole("button", { name: /Not you/ }));
    expect(screen.queryByText("Your session has ended")).toBeNull();
    expect(screen.getByLabelText<HTMLInputElement>("User name").value).toBe("");
    expect(services.session.getState()).toMatchObject({ status: "signedOut", account: null });
    expect(screen.queryByDisplayValue("Cable drum")).toBeNull();
  });

  it("asks before it is lost on the way to another page", async () => {
    await endWhileEditing();
    fireEvent.click(screen.getByRole("link", { name: "Settings" }));
    fireEvent.click(await screen.findByRole("button", { name: "Stay here" }));
    expect(screen.getByText("Your session has ended")).toBeDefined();
  });

  it("shows another user nothing of it", async () => {
    await endWhileEditing(DOCK);
    type("User name", "dock");
    type("Password", "correct horse battery staple");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText(/Read only/)).toBeDefined();
    expect(screen.queryByDisplayValue("Cable drum")).toBeNull();
  });

  const LIST = DATA.lists[0];
  const runOut = async ({ services }: ReturnType<typeof renderApp>) => {
    act(() => {
      services.session.getState().start("token-1", ADMIN, Date.now() + 30);
    });
    await screen.findByText("Your session has ended");
  };
  const signInAgain = async () => {
    type("Password", "correct horse battery staple");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => {
      expect(screen.queryByText("Your session has ended")).toBeNull();
    });
  };
  // Opens a stored list and changes its name.
  const editing = async (answers: Answers = {}) => {
    const app = renderApp({
      path: `/lists/${LIST.id}`,
      fetch: dataServer({ ...SIGNS_IN, ...answers }),
    });
    await screen.findByLabelText("Name of the list");
    type("Name of the list", "Tour 120");
    return app;
  };

  it("comes by itself when its time is over, and keeps an open dialog", async () => {
    const app = renderApp({ path: "/lists/new", fetch: dataServer(SIGNS_IN) });
    fireEvent.click(await screen.findByRole("button", { name: "Add an item" }));
    const dialog = await screen.findByRole("dialog", { name: "New item" });
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "Books" } });
    await runOut(app);
    expect(screen.queryByRole("dialog")).toBeNull();
    await signInAgain();
    const again = await screen.findByRole("dialog", { name: "New item" });
    expect(within(again).getByLabelText<HTMLInputElement>("Name").value).toBe("Books");
  });

  it("comes also when its time was over before the page had looked at it", async () => {
    const { services } = renderApp({ path: "/lists/new", fetch: dataServer(SIGNS_IN) });
    act(() => {
      services.session.getState().start("token-1", ADMIN, Date.now() + 5);
      const until = Date.now() + 20;
      while (Date.now() < until); // a busy device
    });
    expect(await screen.findByText("Your session has ended")).toBeDefined();
  });

  it("leaves it to the server when the clock of the device is wrong", async () => {
    const { services } = renderApp({ path: "/lists/new", fetch: dataServer(SIGNS_IN) });
    act(() => {
      services.session.getState().start("token-1", ADMIN, Date.now() - 60_000);
    });
    expect(await screen.findByRole("button", { name: "Add an item" })).toBeDefined();
    expect(services.session.getState().status).toBe("signedIn");
  });

  it("keeps the changes of a stored record when the cache has forgotten it meanwhile", async () => {
    const app = await editing();
    await runOut(app);
    app.queryClient.removeQueries({ queryKey: ["lists"] });
    await signInAgain();
    expect(screen.getByDisplayValue("Tour 120")).toBeDefined();
    expect(screen.getByText("Not saved yet")).toBeDefined();
  });

  it("keeps them when the server fails at being asked again", async () => {
    let failing = false;
    const app = await editing({
      [`GET /v1/load-lists/${LIST.id}`]: () => (failing ? problem(500) : undefined),
    });
    await runOut(app);
    failing = true;
    await signInAgain();
    await waitFor(() => {
      expect(app.queryClient.isFetching()).toBe(0);
    });
    expect(screen.getByDisplayValue("Tour 120")).toBeDefined();
  });

  it("opens a record with the server's present answer, not with an older copy", async () => {
    const { queryClient, router } = renderApp({ path: "/lists", fetch: dataServer() });
    await screen.findByRole("link", { name: /Tour 118/ });
    const old = { ...LIST, load_list: { ...LIST.load_list, name: "Before the change" } };
    queryClient.setQueryData(["lists", LIST.id], old);
    await act(() => router.navigate(`/lists/${LIST.id}`));
    expect(await screen.findByDisplayValue("Tour 118")).toBeDefined();
  });

  it("is closed on the server when nobody can use it", async () => {
    const sent: SentRequest[] = [];
    const answers = { ...SIGNS_IN, "GET /v1/auth/me": () => problem(500) };
    renderApp({ account: null, fetch: dataServer(answers, sent) });
    signIn();
    await screen.findByText(/The server could not sign you in/);
    await waitFor(() => {
      const logout = sent.find(({ path }) => path === "/v1/auth/logout");
      expect(logout?.token).toBe("Bearer token-2");
    });
  });

  it("is ended on the server at the second try when the first gets no answer", async () => {
    const sent: SentRequest[] = [];
    let tries = 0;
    renderApp({
      path: "/lists",
      fetch: dataServer(
        {
          "POST /v1/auth/logout": () => {
            tries += 1;
            return tries === 1
              ? Promise.reject(new TypeError("network down"))
              : new Response(null, { status: 204 });
          },
        },
        sent,
      ),
    });
    await screen.findByRole("link", { name: /Tour 118/ });
    fireEvent.click(screen.getByRole("link", { name: "Sign out" }));
    await waitFor(() => {
      expect(tries).toBe(2);
    });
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
