/**
 * A stub of the API keys and webhooks routes (IN-01): a small company with keys in every state, an
 * active and a disabled webhook, and a delivery log. It keeps what the screens change, so that a
 * test sees a revoked key go and a new webhook come.
 *
 * Unit tests, stories and end-to-end tests share it: type imports only, so that Playwright can
 * load it.
 */
import type { components } from "../api/schema";

type Schemas = components["schemas"];

// A request as the stub sees it: the path without the base address, the body as text.
interface Request {
  method: string;
  path: string;
  body: string;
}

// An answer; `body` undefined for one without content.
interface Answer {
  status: number;
  body: unknown;
}

const DAY_MS = 86_400_000;
const at = (days: number): string => new Date(Date.now() + days * DAY_MS).toISOString();

/** Ids of the fixture's records. */
export const IDS = {
  erp: "00000000-0000-4000-8000-0000000000e1",
  wms: "00000000-0000-4000-8000-0000000000e2",
  oldTms: "00000000-0000-4000-8000-0000000000e3",
  test: "00000000-0000-4000-8000-0000000000e4",
  tms: "00000000-0000-4000-8000-0000000000f1",
  oldErp: "00000000-0000-4000-8000-0000000000f2",
  delivered: "00000000-0000-4000-8000-0000000000d1",
  dead: "00000000-0000-4000-8000-0000000000d2",
  pending: "00000000-0000-4000-8000-0000000000d3",
} as const;

/** The secrets the stub shows: fake values in the shape of the real ones. */
export const SECRETS = {
  key: "tlo_key_FAKE-fixture-key-not-a-real-secret",
  webhook: "whsec_FAKE-fixture-secret-not-a-real-one",
} as const;

function keys(): Schemas["KeyOut"][] {
  const key = (id: string, name: string, scopes: Schemas["Scope"][]): Schemas["KeyOut"] => ({
    id,
    name,
    scopes,
    created_at: "2026-10-01T08:00:00Z",
    expires_at: at(60),
    revoked_at: null,
    last_used_at: null,
    rotated_from: null,
  });
  return [
    {
      ...key(IDS.erp, "SAP ERP production", ["plans:read", "plans:write", "load_lists:write"]),
      last_used_at: "2026-12-20T09:41:00Z",
    },
    { ...key(IDS.wms, "WMS warehouse 3", ["fleet:read", "articles:read"]), expires_at: at(5) },
    {
      ...key(IDS.oldTms, "TMS old", ["plans:read"]),
      revoked_at: "2026-11-02T10:00:00Z",
    },
    { ...key(IDS.test, "Test system", ["plans:read"]), expires_at: "2026-09-01T00:00:00Z" },
  ];
}

function webhooks(): Schemas["SubscriptionOut"][] {
  return [
    {
      id: IDS.tms,
      label: "TMS production",
      url: "https://tms.example.com/tlo/events?...",
      events: ["plan.ready", "loading.finished"],
      active: true,
      secret_version: 2,
      created_at: "2026-11-15T12:00:00Z",
    },
    {
      id: IDS.oldErp,
      label: "Old ERP",
      url: "https://erp.example.com/hooks/tlo",
      events: ["plan.ready"],
      active: false,
      secret_version: 1,
      created_at: "2026-10-03T12:00:00Z",
    },
  ];
}

function deliveries(): Schemas["DeliveryOut"][] {
  const delivery = (id: string, event: string, status: string): Schemas["DeliveryOut"] => ({
    id,
    event_id: event,
    event_type: "plan.ready",
    status,
    attempts: 1,
    last_status: null,
    last_error: null,
    created_at: "2026-12-20T09:42:00Z",
    next_attempt_at: "2026-12-20T09:42:00Z",
    delivered_at: null,
  });
  return [
    {
      ...delivery(IDS.pending, "00000000-0000-4000-8000-0000000000a3", "pending"),
      attempts: 2,
      last_error: "timeout",
      created_at: "2026-12-21T07:30:00Z",
      next_attempt_at: "2026-12-21T07:35:00Z",
    },
    {
      ...delivery(IDS.dead, "00000000-0000-4000-8000-0000000000a2", "dead"),
      event_type: "loading.finished",
      attempts: 7,
      last_status: 500,
      last_error: "attempts_exhausted",
    },
    {
      ...delivery(IDS.delivered, "00000000-0000-4000-8000-0000000000a1", "delivered"),
      last_status: 204,
      delivered_at: "2026-12-20T09:42:01Z",
    },
  ];
}

/** What the stub holds; the screens change it through the routes. */
export interface IntegrationsState {
  /** The company's API keys, newest first. */
  keys: Schemas["KeyOut"][];
  /** Its webhooks, newest first. */
  webhooks: Schemas["SubscriptionOut"][];
  /** The deliveries of the webhook "TMS production", newest first. */
  deliveries: Schemas["DeliveryOut"][];
  /** Without a signing key the webhook routes answer 503, as the API does. */
  webhooksOff: boolean;
  /** Records created so far, for their ids. */
  created: number;
}

/**
 * A fresh copy of the fixture.
 *
 * @param options - How the company starts.
 * @param options.webhooksOff - The server has no signing key: the webhook routes answer 503.
 * @param options.empty - Nothing has been created yet.
 * @returns The state.
 */
export function integrationsState(
  options: { webhooksOff?: boolean | undefined; empty?: boolean | undefined } = {},
): IntegrationsState {
  const empty = options.empty === true;
  return {
    keys: empty ? [] : keys(),
    webhooks: empty ? [] : webhooks(),
    deliveries: empty ? [] : deliveries(),
    webhooksOff: options.webhooksOff === true,
    created: 0,
  };
}

// A new id for each record the stub creates, as the API gives.
function newId(state: IntegrationsState): string {
  state.created += 1;
  return `00000000-0000-4000-8000-${String(0x100 + state.created).padStart(12, "0")}`;
}

const HOUR_MS = 3_600_000;
const ok = (body: unknown, status = 200): Answer => ({ status, body });
const CODES: Readonly<Record<number, string>> = {
  404: "not_found",
  409: "conflict",
  422: "validation_error",
};
const refused = (status: number, message: string): Answer => ({
  status,
  body: { error: { code: CODES[status] ?? "error", message, details: [] } },
});

// Rotation as `ApiKeyService.rotate` does it: once per key, the old one shortened or revoked.
function rotate(state: IntegrationsState, key: Schemas["KeyOut"], body: string): Answer {
  const now = Date.now();
  if (key.revoked_at !== null || Date.parse(key.expires_at) <= now) {
    return refused(409, "only an active key can be rotated");
  }
  if (state.keys.some(({ rotated_from }) => rotated_from === key.id)) {
    return refused(409, "this key was rotated already; rotate its successor");
  }
  const { overlap_hours: overlap = 24 } = JSON.parse(body || "{}") as { overlap_hours?: number };
  const lifetime = Date.parse(key.expires_at) - Date.parse(key.created_at);
  const replacement = {
    ...key,
    id: newId(state),
    rotated_from: key.id,
    last_used_at: null,
    created_at: new Date(now).toISOString(),
    expires_at: new Date(now + lifetime).toISOString(),
  };
  if (overlap === 0) {
    key.revoked_at = new Date(now).toISOString();
  } else {
    const ends = Math.min(Date.parse(key.expires_at), now + overlap * HOUR_MS);
    key.expires_at = new Date(ends).toISOString();
  }
  state.keys = [replacement, ...state.keys];
  return ok({ ...replacement, token: SECRETS.key }, 201);
}

function keyAnswer(state: IntegrationsState, { method, path, body }: Request): Answer | undefined {
  if (path === "/v1/api-keys") {
    if (method === "GET") {
      return ok(state.keys);
    }
    const asked = JSON.parse(body) as {
      name: string;
      scopes: Schemas["Scope"][];
      expires_in_days?: number;
    };
    const created: Schemas["KeyOut"] = {
      id: newId(state),
      name: asked.name,
      scopes: asked.scopes,
      created_at: new Date().toISOString(),
      expires_at: at(asked.expires_in_days ?? 90),
      revoked_at: null,
      last_used_at: null,
      rotated_from: null,
    };
    state.keys = [created, ...state.keys];
    return ok({ ...created, token: SECRETS.key }, 201);
  }
  const match = /^\/v1\/api-keys\/([\w-]+)\/(rotate|revoke)$/.exec(path);
  const key = state.keys.find(({ id }) => id === match?.[1]);
  if (method !== "POST" || match === null || key === undefined) {
    return match === null ? undefined : refused(404, "no such API key");
  }
  if (match[2] === "rotate") {
    return rotate(state, key, body);
  }
  // Revoking again changes nothing.
  key.revoked_at ??= new Date().toISOString();
  return ok(undefined, 204);
}

const WEBHOOKS_OFF: Answer = {
  status: 503,
  body: {
    error: { code: "service_unavailable", message: "webhooks are not configured", details: [] },
  },
};

function newWebhook(state: IntegrationsState, body: string): Answer {
  const asked = JSON.parse(body) as Pick<Schemas["SubscriptionOut"], "label" | "url" | "events">;
  if (!asked.url.startsWith("https://")) {
    return refused(422, "the address must use https");
  }
  if (asked.url.includes("localhost")) {
    return refused(422, "the host must be a public name");
  }
  const created = {
    ...asked,
    id: newId(state),
    active: true,
    secret_version: 1,
    created_at: new Date().toISOString(),
  };
  state.webhooks = [created, ...state.webhooks];
  return ok({ ...created, secret: SECRETS.webhook }, 201);
}

function resend(state: IntegrationsState, deliveryId: string): Answer {
  const old = state.deliveries.find(({ id }) => id === deliveryId);
  if (old === undefined) {
    return refused(404, "no such delivery");
  }
  if (state.webhooks.find(({ id }) => id === IDS.tms)?.active !== true) {
    return refused(409, "the webhook is disabled");
  }
  if (old.status === "pending") {
    return refused(409, "the delivery is still being tried");
  }
  const again = {
    ...old,
    id: newId(state),
    status: "pending",
    attempts: 0,
    last_status: null,
    last_error: null,
    delivered_at: null,
    created_at: new Date().toISOString(),
  };
  state.deliveries = [again, ...state.deliveries];
  return ok({ id: again.id }, 202);
}

function webhookAnswer(state: IntegrationsState, request: Request): Answer | undefined {
  const { method, path, body } = request;
  if (!path.startsWith("/v1/webhooks")) {
    return undefined;
  }
  if (state.webhooksOff) {
    return WEBHOOKS_OFF;
  }
  if (path === "/v1/webhooks") {
    return method === "GET" ? ok(state.webhooks) : newWebhook(state, body);
  }
  const again = /^\/v1\/webhooks\/deliveries\/([\w-]+)\/resend$/.exec(path);
  if (again !== null) {
    return resend(state, again[1] ?? "");
  }
  const match = /^\/v1\/webhooks\/([\w-]+)\/(deliveries|rotate-secret|disable)$/.exec(path);
  const hook = state.webhooks.find(({ id }) => id === match?.[1]);
  if (match === null || hook === undefined) {
    return match === null ? undefined : refused(404, "no such webhook");
  }
  switch (`${method} ${match[2] ?? ""}`) {
    case "GET deliveries":
      return ok(hook.id === IDS.tms ? state.deliveries : []);
    case "POST rotate-secret":
      if (!hook.active) {
        return refused(409, "the webhook is disabled");
      }
      hook.secret_version += 1;
      return ok({ id: hook.id, secret_version: hook.secret_version, secret: SECRETS.webhook });
    case "POST disable":
      // As the API does: pending deliveries are given up with the webhook.
      hook.active = false;
      if (hook.id === IDS.tms) {
        for (const delivery of state.deliveries.filter(({ status }) => status === "pending")) {
          delivery.status = "dead";
          delivery.last_error = "subscription_disabled";
        }
      }
      return ok(undefined, 204);
    default:
      return undefined;
  }
}

/**
 * The stub's answer to a request, or `undefined` when the request is not about keys or webhooks.
 *
 * @param state - What the stub holds; changed by the request.
 * @param request - Method, path and body.
 * @returns The answer.
 */
export function integrationsAnswer(state: IntegrationsState, request: Request): Answer | undefined {
  return keyAnswer(state, request) ?? webhookAnswer(state, request);
}
