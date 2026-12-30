import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { createMemoryRouter } from "react-router";
import { RouterProvider } from "react-router/dom";
import { fireEvent, within } from "storybook/test";

import { createApiClient } from "../api/client";
import { createI18n } from "../i18n";
import { RESOURCES } from "../i18n/resources";
import { createPreferences } from "../stores/preferences";
import { createSession, type Account } from "../stores/session";
import { createWorkspace } from "../stores/workspace";
import { ADMIN, DOCK, PLANNER } from "../test/account";
import { DATA, dataServer, problem } from "../test/data-server";
import { IDS, integrationsState } from "../test/integrations";
import { integrationsServer } from "../test/integrations-server";
import { splitAnswer, splitFleet, type SplitKind } from "../test/split";
import { ssoState } from "../test/sso";
import { variantsAnswer, type VariantsKind } from "../test/variants";
import {
  EMPTY,
  INCOMPLETE,
  json,
  PLAN,
  PLAN_LIST,
  PLAN_PAGE,
  PLAN_PATH,
  OUTDATED,
  REEFER,
  REEFER_SET_AFTER,
  REFUSED,
  server,
} from "../test/plans";
import { AppProviders, createQueryClient } from "./AppProviders";
import { loadedRoutes } from "./routes";
import { PENDING_KEY } from "./sso";

// Every screen loaded up front, so the story shows it at once (the app loads them on demand).
const ROUTES = await loadedRoutes();

interface ScreenProps {
  /** Address in the app. */
  path: string;
  /** The stub server. */
  fetch: typeof globalThis.fetch;
  /** Theme of the toolbar. */
  theme?: "light" | "dark";
  /** How the load is shown: drawn, unless the story is about the 3D picture. */
  view?: "scene" | "drawing";
  /** Who is signed in: an administrator unless said otherwise, `null` for nobody. */
  account?: Account | null;
  /** Language of the interface: English unless the story is about another one. */
  language?: "en" | "de" | "fr";
  /** Width of the screen (px), for a story about a narrow phone. */
  width?: number;
}

// The whole app at an address, with a stub server.
function Screen(props: ScreenProps) {
  const { path, fetch, theme = "light", view = "drawing", account = ADMIN } = props;
  const { language = "en", width } = props;
  const [app] = useState(() => {
    const workspace = createWorkspace();
    workspace.setState({ view });
    const preferences = createPreferences("en");
    preferences.setState({ theme });
    const session = createSession();
    if (account !== null) {
      session.getState().start("token-1", account);
    }
    return {
      services: {
        preferences,
        workspace,
        session,
        api: createApiClient({
          baseUrl: "http://api.test",
          fetch,
          token: () => session.getState().token,
          onRefused: (token) => {
            session.getState().expire(token);
          },
        }),
      },
      i18n: createI18n(language, RESOURCES),
      queryClient: createQueryClient(),
      router: createMemoryRouter(ROUTES, { initialEntries: [path] }),
    };
  });
  const screen = (
    <AppProviders services={app.services} i18n={app.i18n} queryClient={app.queryClient}>
      <RouterProvider router={app.router} />
    </AppProviders>
  );
  return width === undefined ? screen : <div style={{ width }}>{screen}</div>;
}

/** Whole screens in every state, with a stub server. */
const meta: Meta<typeof Screen> = {
  title: "Screens",
  component: Screen,
  parameters: { layout: "fullscreen" },
  render: (args, { globals }) => {
    const theme = globals.theme === "dark" ? "dark" : "light";
    return <Screen key={theme} {...args} theme={theme} />;
  },
};
export default meta;

type Story = StoryObj<typeof Screen>;

const never = () => new Promise<Response>(() => undefined);
const down: typeof globalThis.fetch = () => Promise.reject(new TypeError("network down"));
const plan = (answer: unknown) => server({ [PLAN_PATH]: () => json(answer) });

export const Plan: Story = { args: { path: PLAN_PAGE, fetch: plan(PLAN), view: "scene" } };
export const PlanDrawing: Story = { args: { path: PLAN_PAGE, fetch: plan(PLAN) } };
export const PlanRefused: Story = { args: { path: PLAN_PAGE, fetch: plan(REFUSED) } };
export const PlanOutdated: Story = { args: { path: PLAN_PAGE, fetch: plan(OUTDATED) } };
export const PlanIncomplete: Story = { args: { path: PLAN_PAGE, fetch: plan(INCOMPLETE) } };
export const PlanEmpty: Story = { args: { path: PLAN_PAGE, fetch: plan(EMPTY) } };
// A reefer with a movable bulkhead (TE-02, P2.76): drawn in place, and its step at the bay.
export const PlanReefer: Story = { args: { path: PLAN_PAGE, fetch: plan(REEFER), view: "scene" } };
export const DockBulkheadStep: Story = {
  args: { path: `${PLAN_PAGE}/dock?step=13`, fetch: plan(REEFER) },
};
export const DockBulkheadAfterLoading: Story = {
  args: { path: `${PLAN_PAGE}/dock?step=done`, fetch: plan(REEFER_SET_AFTER) },
};
export const PlanLoading: Story = {
  args: { path: PLAN_PAGE, fetch: server({ [PLAN_PATH]: never }) },
};
export const PlanNotFound: Story = { args: { path: PLAN_PAGE, fetch: server({}) } };
export const PlanOffline: Story = { args: { path: PLAN_PAGE, fetch: down } };
export const Plans: Story = {
  args: { path: "/", fetch: server({ "/v1/plans": () => json(PLAN_LIST) }) },
};
export const PlansEmpty: Story = {
  args: { path: "/", fetch: server({ "/v1/plans": () => json([]) }) },
};
export const SettingsPage: Story = { args: { path: "/settings", fetch: server({}) } };

const signedOutServer = dataServer();
export const SignIn: Story = { args: { path: "/", fetch: signedOutServer, account: null } };
// Company sign-in (ADR-0054): the company number typed, then the button pressed.
const COMPANY = "0b0f4a4e-6c8e-4c39-9d43-1f4b2f7c9a10";
const company: Story["play"] = async ({ canvas, userEvent }) => {
  await userEvent.type(await canvas.findByLabelText(/Company number|Numéro d'entreprise/), COMPANY);
  await userEvent.click(
    canvas.getByRole("button", { name: /company account|compte d'entreprise/ }),
  );
};
const ssoServer = (answer: () => Response) => dataServer({ "POST /v1/auth/sso/start": answer });
export const SignInSsoLeaving: Story = {
  args: {
    path: "/",
    account: null,
    fetch: ssoServer(() =>
      json({
        authorization_url: "https://login.example.com/auth?client_id=tlo",
        state: "story",
        expires_at: "2026-12-27T10:10:00Z",
      }),
    ),
  },
  play: company,
};
export const SignInSsoNotSetUp: Story = {
  args: { path: "/", account: null, fetch: ssoServer(() => problem(404)) },
  play: company,
};
// A long host on the narrowest phone, in French: the address breaks, nothing overflows.
export const SignInSsoLeavingPhone: Story = {
  args: {
    path: "/",
    account: null,
    language: "fr",
    width: 320,
    fetch: ssoServer(() =>
      json({
        authorization_url: "https://login.microsoftonline.com:8443/organizations/oauth2/authorize",
        state: "story",
        expires_at: "2026-12-27T10:10:00Z",
      }),
    ),
  },
  play: company,
};
// A browser that refuses site storage: said before leaving.
export const SignInSsoStorage: Story = {
  beforeEach: () => {
    const original = Object.getOwnPropertyDescriptor(window, "sessionStorage");
    Object.defineProperty(window, "sessionStorage", {
      configurable: true,
      get: () => {
        throw new DOMException("blocked", "SecurityError");
      },
    });
    return () => {
      if (original) {
        Object.defineProperty(window, "sessionStorage", original);
      }
    };
  },
  args: { path: "/", account: null, fetch: ssoServer(() => problem(500)) },
  play: company,
};
// The longest labels (French) on the narrowest phone: the buttons wrap, nothing overflows.
export const SignInFrenchPhone: Story = {
  args: { path: "/", fetch: signedOutServer, account: null, language: "fr", width: 320 },
};
export const SessionEnded: Story = {
  args: {
    path: "/",
    fetch: server({ "/v1/plans": () => json({ error: { message: "sign in" } }, 401) }),
  },
};

// Coming back from the company's identity provider (ADR-0054). A story that gets as far as the
// API finds a sign-in this tab started (each its own state: an answer is handled once).
function pending(state: string) {
  return () => {
    const entry = { state, verifier: "v".repeat(43), returnTo: "/", startedAt: Date.now() };
    sessionStorage.setItem(PENDING_KEY, JSON.stringify(entry));
  };
}
export const SsoFinishing: Story = {
  beforeEach: pending("story-finishing"),
  args: {
    path: "/auth/callback?code=c&state=story-finishing",
    fetch: dataServer({ "POST /v1/auth/sso/callback": never }),
    account: null,
  },
};
export const SsoNoRole: Story = {
  beforeEach: pending("story-no-role"),
  args: {
    path: "/auth/callback?code=c&state=story-no-role",
    fetch: dataServer({ "POST /v1/auth/sso/callback": () => problem(403) }),
    account: null,
  },
};
export const SsoBusy: Story = {
  beforeEach: pending("story-busy"),
  args: {
    path: "/auth/callback?code=c&state=story-busy",
    fetch: dataServer({ "POST /v1/auth/sso/callback": () => problem(503) }),
    account: null,
  },
};
export const SsoOffline: Story = {
  beforeEach: pending("story-offline"),
  args: { path: "/auth/callback?code=c&state=story-offline", fetch: down, account: null },
};
export const SsoCancelled: Story = {
  args: { path: "/auth/callback?error=access_denied", fetch: signedOutServer, account: null },
};
export const SsoInvalidLink: Story = {
  args: { path: "/auth/callback?code=c&state=stale", fetch: signedOutServer, account: null },
};

const data = dataServer();
const none = (path: string) => dataServer({ [`GET ${path}`]: () => json([]) });
// Computing a plan (P1.51): the form, the empty states and the role without the right.
export const NewPlan: Story = { args: { path: "/plans/new", fetch: data } };
export const NewPlanNoList: Story = {
  args: { path: "/plans/new", fetch: none("/v1/load-lists") },
};
export const NewPlanReadOnly: Story = {
  args: { path: "/plans/new", fetch: data, account: DOCK },
};
// Splitting a list over several vehicles (P2.27): the form and the three kinds of result.
const splitData = (kind: SplitKind) =>
  dataServer({
    "GET /v1/vehicles": () => json(splitFleet(DATA.vehicles)),
    "POST /v1/splits": () =>
      json(
        splitAnswer(kind, splitFleet(DATA.vehicles), [
          PLAN,
          { ...PLAN, id: "00000000-0000-4000-8000-000000000778" },
        ]),
        201,
      ),
  });
const splitResult = (kind: SplitKind): Story => ({
  args: { path: "/plans/split", fetch: splitData(kind) },
  play: async ({ canvas, userEvent }) => {
    await userEvent.click(await canvas.findByRole("button", { name: "Split the load" }));
    await canvas.findByRole("heading", { name: "Result" });
  },
});
export const Split: Story = { args: { path: "/plans/split", fetch: splitData("validated") } };
export const SplitValidated = splitResult("validated");
export const SplitIncomplete = splitResult("incomplete");
export const SplitRefused = splitResult("refused");
// Comparing plan variants (P2.28): the form and the three kinds of result.
const variantsData = (kind: VariantsKind) =>
  dataServer({
    "GET /v1/vehicles": () => json(splitFleet(DATA.vehicles)),
    "POST /v1/variants": () =>
      json(
        variantsAnswer(kind, splitFleet(DATA.vehicles), [
          PLAN,
          { ...PLAN, id: "00000000-0000-4000-8000-000000000779" },
        ]),
        201,
      ),
  });
const variantsResult = (kind: VariantsKind): Story => ({
  args: { path: "/plans/variants", fetch: variantsData(kind) },
  play: async ({ canvas, userEvent }) => {
    await userEvent.click(await canvas.findByRole("button", { name: "Compare variants" }));
    await canvas.findByRole("heading", { name: "Comparison" });
  },
});
export const Variants: Story = { args: { path: "/plans/variants", fetch: variantsData("three") } };
export const VariantsCompared = variantsResult("three");
export const VariantsOneVehicle = variantsResult("one_vehicle");
export const VariantsRefused = variantsResult("refused");
export const Fleet: Story = { args: { path: "/fleet", fetch: data } };
export const FleetEmpty: Story = { args: { path: "/fleet", fetch: none("/v1/vehicles") } };
export const Catalogue: Story = {
  args: { path: "/fleet/new", fetch: data },
  play: async ({ canvas, userEvent }) => {
    const [values] = await canvas.findAllByText(/All values with their sources/);
    if (values) {
      await userEvent.click(values);
    }
  },
};
export const VehicleFromCatalogue: Story = {
  args: { path: "/fleet/new?model=container-20-gp", fetch: data },
};
export const Vehicle: Story = {
  args: { path: `/fleet/${DATA.vehicles[0].id}`, fetch: data },
};
export const VehicleReadOnly: Story = {
  args: { path: `/fleet/${DATA.vehicles[0].id}`, fetch: data, account: DOCK },
};
export const Articles: Story = { args: { path: "/articles", fetch: data } };
export const ArticlesEmpty: Story = { args: { path: "/articles", fetch: none("/v1/articles") } };
export const Article: Story = {
  args: { path: `/articles/${DATA.articles[0].id}`, fetch: data },
};
export const ArticleWithErrors: Story = {
  args: { path: "/articles/new", fetch: data },
  play: async ({ canvas, userEvent }) => {
    await userEvent.click(await canvas.findByRole("button", { name: "Save" }));
  },
};
export const Lists: Story = { args: { path: "/lists", fetch: data } };
export const ListsEmpty: Story = { args: { path: "/lists", fetch: none("/v1/load-lists") } };

// The editor with a list whose lines are estimated or suspicious.
const LIST_PAGE = `/lists/${DATA.lists[0].id}`;
const doubtful = dataServer({
  [`GET /v1/load-lists/${DATA.lists[0].id}`]: () =>
    json({ ...DATA.lists[0], load_list: DATA.files.removal.answer.load_list }),
});
// The button that opens a dialog, pressed as a user would.
const press =
  (name: string | RegExp): NonNullable<Story["play"]> =>
  async ({ canvas, userEvent }) => {
    await userEvent.click(await canvas.findByRole("button", { name }));
  };
export const ListEmpty: Story = { args: { path: "/lists/new", fetch: data } };
export const ListWithStops: Story = { args: { path: LIST_PAGE, fetch: data } };
export const ListFindings: Story = { args: { path: LIST_PAGE, fetch: doubtful } };
export const ListLineOpen: Story = {
  args: { path: LIST_PAGE, fetch: doubtful },
  play: press(/Check the figures: Toolbox/),
};
export const ListItemsOpen: Story = {
  args: { path: "/lists/new", fetch: data },
  play: press("Common items"),
};
export const ListImportOpen: Story = {
  args: { path: "/lists/new", fetch: data },
  play: press("Import a file"),
};

// API keys and webhooks (IN-01, P2.22): a stub of its own per story, since the screens change
// it. It lives as long as the Storybook page: reload the page to start a story afresh.
const INTEGRATIONS = "/settings/integrations";
const integrations = (options: Parameters<typeof integrationsState>[0] = {}) =>
  integrationsServer(integrationsState(options));
export const Integrations: Story = { args: { path: INTEGRATIONS, fetch: integrations() } };
export const IntegrationsEmpty: Story = {
  args: { path: INTEGRATIONS, fetch: integrations({ empty: true }) },
};
export const IntegrationsNewKey: Story = {
  args: { path: INTEGRATIONS, fetch: integrations() },
  play: press("Create key"),
};
export const IntegrationsKeyShown: Story = {
  args: { path: INTEGRATIONS, fetch: integrations() },
  // Rotating the first key: the new one is shown once. Dialogs open outside the canvas.
  play: async ({ canvas, canvasElement, userEvent }) => {
    const [rotate] = await canvas.findAllByRole("button", { name: "Rotate" });
    if (rotate) {
      await userEvent.click(rotate);
    }
    const page = within(canvasElement.ownerDocument.body);
    const ask = await page.findByRole("dialog", { name: /Rotate the key/ });
    await userEvent.click(within(ask).getByRole("button", { name: "Rotate" }));
    await page.findByRole("dialog", { name: /New key for/ });
  },
};
export const IntegrationsWebhooks: Story = {
  args: { path: `${INTEGRATIONS}?tab=webhooks`, fetch: integrations() },
};
export const IntegrationsWebhooksOff: Story = {
  args: { path: `${INTEGRATIONS}?tab=webhooks`, fetch: integrations({ webhooksOff: true }) },
};
export const IntegrationsAdminsOnly: Story = {
  args: { path: INTEGRATIONS, fetch: integrations(), account: PLANNER },
};
export const Webhook: Story = {
  args: { path: `${INTEGRATIONS}/webhooks/${IDS.tms}`, fetch: integrations() },
};
export const WebhookDisabled: Story = {
  args: { path: `${INTEGRATIONS}/webhooks/${IDS.oldErp}`, fetch: integrations() },
};

// Single sign-on (IN-10, P2.72): a stub of its own per story, as for the integrations.
const SSO = "/settings/sso";
const sso = (options: Parameters<typeof ssoState>[0] = {}) =>
  integrationsServer(integrationsState(), [], ssoState(options));
export const SingleSignOnNew: Story = { args: { path: SSO, fetch: sso() } };
export const SingleSignOnOidc: Story = { args: { path: SSO, fetch: sso({ provider: "oidc" }) } };
export const SingleSignOnSaml: Story = {
  args: { path: SSO, fetch: sso({ provider: "saml", refreshError: true }) },
};
export const SingleSignOnWithoutSaml: Story = {
  args: { path: SSO, fetch: sso({ samlOff: true }) },
};
export const SingleSignOnRemove: Story = {
  args: { path: SSO, fetch: sso({ provider: "oidc" }) },
  play: press("Remove provider"),
};
export const SingleSignOnNoAddress: Story = {
  args: { path: SSO, fetch: sso({ provider: "oidc", noAddress: true }) },
};
export const SingleSignOnCertificateSoon: Story = {
  args: { path: SSO, fetch: sso({ provider: "saml", certificateEnds: 10 }) },
};
export const SingleSignOnListsFailed: Story = {
  args: { path: SSO, fetch: sso({ provider: "saml", customersFail: true }) },
};
export const SingleSignOnRefused: Story = {
  args: { path: SSO, fetch: sso({ provider: "oidc", noSecretKey: true }) },
  play: press("Save"),
};
export const SingleSignOnTurningOff: Story = {
  args: { path: SSO, fetch: sso({ provider: "oidc" }) },
  // Toggled without scrolling to it: scrolled, the sticky editor bar would cover the fields above
  // and the contrast check would measure them against the bar.
  play: async ({ canvas }) => {
    await fireEvent.click(
      await canvas.findByRole("switch", { name: "Allow sign-in with this provider" }),
    );
  },
};
export const SingleSignOnAdminsOnly: Story = {
  args: { path: SSO, fetch: sso(), account: PLANNER },
};
