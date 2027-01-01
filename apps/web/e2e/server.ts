/** Answers of a stub API for the end-to-end tests: the fixtures of the unit tests. */
import { readFileSync } from "node:fs";

import { expect, type Page } from "@playwright/test";

import {
  integrationsAnswer,
  integrationsState,
  type IntegrationsState,
} from "../src/test/integrations.ts";
import { masterDataAnswer, type MasterData } from "../src/test/master-data.ts";
import { splitAnswer, splitFleet, type SplitKind } from "../src/test/split.ts";
import { variantsAnswer, type VariantsKind } from "../src/test/variants.ts";
import { ssoAnswer, ssoState, type SsoState } from "../src/test/sso.ts";

const read = (name: string): unknown =>
  JSON.parse(readFileSync(new URL(`../src/test/fixtures/${name}.json`, import.meta.url), "utf-8"));

/** The plan answer written by tools/web/plan_fixture.py. */
export const PLAN = read("plan") as {
  id: string;
  status: string;
  figures: { units_loaded: number };
};

/**
 * A reefer with the movable bulkhead B1 set before step 13 (P2.76), written by
 * tools/web/plan_fixture.py; served at the reference plan's address with `serve({ plan })`.
 */
export const REEFER = { ...(read("reefer") as Record<string, unknown>), id: PLAN.id };

/**
 * The reference plan held by one top-over strap after step 2 (ADR-0079, P2.88), as the API gives
 * it in the lashing mode; served at the reference plan's address with `serve({ plan })`.
 */
export const STRAPPED: Record<string, unknown> = strapped();

function strapped(): Record<string, unknown> {
  const answer = structuredClone(read("plan")) as {
    plan: Record<string, unknown>;
    validation: Record<string, unknown>[];
    instructions: {
      steps: { rank: number; findings: number[]; strap_placement?: unknown }[];
      straps: unknown[];
    };
  };
  answer.plan.valid_only_with_straps = true;
  answer.plan.straps = [
    { left_anchor: 0, right_anchor: 1, x_cm: 45, credited_to: "FR-310/2", after_rank: 2 },
  ];
  answer.instructions.straps = [
    {
      number: 1,
      after_step: 2,
      credited_to: "FR-310/2",
      x_cm: 45,
      left: { x_cm: 45, y_cm: -5, z_cm: 0 },
      right: { x_cm: 45, y_cm: 250, z_cm: 0 },
      path: [
        { y_cm: -5, z_cm: 0 },
        { y_cm: 0, z_cm: 100 },
        { y_cm: 240, z_cm: 100 },
        { y_cm: 250, z_cm: 0 },
      ],
      problem: null,
      stf_n: 2500,
      stf_max_n: 5000,
      lc_n: 20_000,
      left_point: 0,
      right_point: 1,
    },
  ];
  answer.validation.push({
    code: "lashing_required",
    severity: "warning",
    message: "FR-310/2: held against sideways tipping only by strap 1",
    measured: null,
    limit: null,
    unit_of_measure: null,
    unit_ids: ["FR-310/2"],
    line_ids: [],
  });
  const second = answer.instructions.steps.find((step) => step.rank === 2);
  second?.findings.push(answer.validation.length - 1);
  // How precisely it must stand (ADR-0081, P2.92): y 120..240 in the 245 cm wide body.
  if (second !== undefined) {
    second.strap_placement = {
      column_step: 2,
      floor: true,
      below_steps: [],
      wall: "right wall",
      distance_cm: 5,
      tolerance_cm: 5,
      exact_reason: null,
    };
  }
  return answer;
}

/** Free spaces, places and the plan with one more piece, written by tools/web/plan_fixture.py. */
export const FILL = read("fill") as {
  free_spaces: unknown;
  suggestions: unknown;
  added: { id: string; figures: unknown; plan: { placements: { unit_id: string }[] } };
};

/** A removal, three rental vehicles, the rental answer and the stored plan (rental_fixture.py). */
export const RENTAL = read("rental") as {
  vehicles: { id: string; vehicle: { name: string } }[];
  list: { id: string; load_list: { name: string; lines: { quantity: number }[] } };
  rental: unknown;
  plan: { id: string; plan: { placements: unknown[] } };
};

// The rental flow (LO-02): its list, vehicles, answer and plan come before the master data.
function rentalAnswers(): Record<string, Answer> {
  const { list, vehicles, rental, plan } = RENTAL;
  const summary = {
    id: list.id,
    name: list.load_list.name,
    lines: list.load_list.lines.length,
    units: list.load_list.lines.reduce((sum, line) => sum + line.quantity, 0),
  };
  return {
    "GET /v1/load-lists": { status: 200, body: [summary] },
    [`GET /v1/load-lists/${list.id}`]: { status: 200, body: list },
    "GET /v1/vehicles": { status: 200, body: vehicles },
    "POST /v1/rental": { status: 200, body: rental },
    "POST /v1/plans": { status: 201, body: plan },
    [`GET /v1/plans/${plan.id}`]: { status: 200, body: plan },
  };
}

/** Vehicles, articles, lists and files written by tools/web/master_data_fixture.py. */
export const DATA = read("master-data") as MasterData;

// The split screen (P2.27): two vehicles; their plans are the fixture's plan and the filled one.
function splitAnswers(kind: SplitKind): Record<string, Answer> {
  const fleet = splitFleet(DATA.vehicles as readonly { id: string; vehicle: { name: string } }[]);
  return {
    "GET /v1/vehicles": { status: 200, body: fleet },
    "POST /v1/splits": { status: 201, body: splitAnswer(kind, fleet, [PLAN, FILL.added]) },
  };
}

// The variants screen (P2.28): two vehicles; the variants open the fixture's and the filled plan.
function variantsAnswers(kind: VariantsKind): Record<string, Answer> {
  const fleet = splitFleet(DATA.vehicles as readonly { id: string; vehicle: { name: string } }[]);
  return {
    "GET /v1/vehicles": { status: 200, body: fleet },
    "POST /v1/variants": { status: 201, body: variantsAnswer(kind, fleet, [PLAN, FILL.added]) },
  };
}

/** Who signs in, with the only password the stub accepts. */
export const USER = {
  company: "00000000-0000-4000-8000-0000000000c0",
  login: "planner",
  password: "correct horse battery staple",
};
const TOKEN = "token-of-the-end-to-end-tests";

const LIST = [
  {
    id: PLAN.id,
    name: "Tour 118",
    status: PLAN.status,
    vehicle_id: null,
    load_list_id: null,
    placed: PLAN.figures.units_loaded,
    unplaced: 0,
  },
];

interface Answer {
  status: number;
  body: unknown;
}
const error = (status: number, code: string): Answer => ({
  status,
  body: { error: { code, message: code, details: [] } },
});

// Signing in and out; `undefined` for any other address.
function session(method: string, path: string, body: string): Answer | undefined {
  if (path === "/v1/auth/logout") {
    return { status: 204, body: undefined };
  }
  if (path === "/v1/auth/me") {
    const roles = [{ role: "admin", site_id: null }];
    return { status: 200, body: { user_id: USER.company, tenant_id: USER.company, roles } };
  }
  if (`${method} ${path}` !== "POST /v1/auth/login") {
    return undefined;
  }
  const { tenant, login, password } = JSON.parse(body) as Record<string, string>;
  return tenant === USER.company && login === USER.login && password === USER.password
    ? { status: 200, body: { token: TOKEN, expires_at: "", user_id: USER.company } }
    : error(401, "unauthorized");
}

/** A request the stub answered. */
export interface Asked {
  method: string;
  path: string;
  token: string | null;
  body: string;
}

/** How the stub behaves; see {@link serve}. */
export interface ServeOptions {
  offline?: boolean;
  ended?: boolean;
  plan?: unknown;
  rental?: boolean;
  /** API keys and webhooks (IN-01); a fresh copy of the fixture by default. */
  integrations?: IntegrationsState;
  /** Single sign-on settings and customers (IN-10); none set up by default. */
  sso?: SsoState;
  /** A second vehicle and this answer to a split (CA-03, LO-03); no split by default. */
  split?: SplitKind;
  /** A second vehicle and this answer to a comparison of variants (CA-05); none by default. */
  variants?: VariantsKind;
}

/**
 * Answer the app's API calls without a server; with `offline` no call gets an answer, with `ended`
 * the server no longer knows the session; `plan` replaces the plan of the fixture; `rental`
 * answers the rental flow with its own fixture; `integrations` holds the API keys and webhooks,
 * which the screens change, `sso` the single sign-on settings, `split` the answer to a split
 * over the fixture's vehicle and a second one and `variants` the answer to a comparison.
 * Returns the requests as they come in.
 */
export async function serve(
  page: Page,
  {
    offline = false,
    ended = false,
    plan = PLAN,
    rental = false,
    integrations = integrationsState(),
    sso = ssoState(),
    split,
    variants,
  }: ServeOptions = {},
): Promise<Asked[]> {
  const asked: Asked[] = [];
  const plans: Record<string, unknown> = {
    "/v1/plans": LIST,
    [`/v1/plans/${PLAN.id}`]: plan,
    [`/v1/plans/${PLAN.id}/free-spaces`]: FILL.free_spaces,
    [`/v1/plans/${FILL.added.id}`]: FILL.added,
  };
  // The fill routes (RP-01): the checked places, and the plan with the piece at place 1.
  const fills: Record<string, Answer> = {
    [`POST /v1/plans/${PLAN.id}/suggestions`]: { status: 200, body: FILL.suggestions },
    [`POST /v1/plans/${PLAN.id}/items`]: { status: 201, body: FILL.added },
    // Computing a plan (P1.51): the server answers with the fixture's plan, checked and stored.
    "POST /v1/plans": { status: 201, body: plan },
    [`POST /v1/plans/${PLAN.id}/recompute`]: { status: 201, body: plan },
    ...(rental ? rentalAnswers() : {}),
    ...(split === undefined ? {} : splitAnswers(split)),
    ...(variants === undefined ? {} : variantsAnswers(variants)),
  };
  await page.unroute("**/api/**");
  await page.route("**/api/**", async (route) => {
    if (offline) {
      await route.abort();
      return;
    }
    const request = route.request();
    const path = new URL(request.url()).pathname.replace("/api", "");
    const method = request.method();
    const body = request.postData() ?? "";
    const token = (await request.headerValue("Authorization"))?.replace("Bearer ", "") ?? null;
    asked.push({ method, path, token, body });
    const answer: Answer =
      path === "/health"
        ? { status: 200, body: { status: "ok", version: "1.0.0", components: [] } }
        : path !== "/v1/auth/login" && (ended || token !== TOKEN)
          ? error(401, "unauthorized")
          : (session(method, path, body) ??
            fills[`${method} ${path}`] ??
            (path in plans ? { status: 200, body: plans[path] } : undefined) ??
            integrationsAnswer(integrations, { method, path, body }) ??
            ssoAnswer(sso, { method, path, body }) ??
            masterDataAnswer(DATA, { method, path, body }) ??
            error(404, "not_found"));
    await (answer.status === 204
      ? route.fulfill({ status: 204 })
      : route.fulfill({ status: answer.status, json: answer.body }));
  });
  return asked;
}

/** Fill in the sign-in form and send it; the page that was opened follows. */
export async function signIn(page: Page): Promise<void> {
  await page.getByLabel("Company number").fill(USER.company);
  await page.getByLabel("User name").fill(USER.login);
  await page.getByLabel("Password", { exact: true }).fill(USER.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Sign in" })).toHaveCount(0);
}

/** Open an address as a signed-in user: every load of the page asks for the sign-in. */
export async function open(page: Page, path: string): Promise<void> {
  await page.goto(path);
  await signIn(page);
}

/** Wait for the 3D picture: machines without a graphics card take their time. */
export async function pictureReady(page: Page): Promise<void> {
  await expect(page.locator("[data-ready=true]")).toBeVisible({ timeout: 45_000 });
}

/** Open the plan screen and wait until the plan is drawn. */
export async function openPlan(page: Page): Promise<void> {
  await open(page, `/plans/${PLAN.id}`);
  await expect(page.getByRole("heading", { level: 1, name: "Tour 118" })).toBeVisible();
}
