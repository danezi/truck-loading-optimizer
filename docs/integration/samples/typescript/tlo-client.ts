/**
 * A small client for the TLO public API v1 in TypeScript, with the built-in `fetch` only.
 *
 * It shows the rules every integration needs (docs/integration): an API key as a bearer
 * token; a fresh `Idempotency-Key` per POST that creates a record, reused on retry; 429 and
 * 503 retried after `Retry-After`; lists followed page by page through `Link: rel="next"`;
 * errors read from `{"error": {"code", "message", "request_id"}}`.
 *
 * Run it with Node.js 24 (`node tlo-client.ts`), `TLO_API_URL` and `TLO_API_KEY` (scopes
 * `fleet:read`, `fleet:write`): it creates three vehicles (`VEHICLE`), lists them two
 * per page and prints a JSON summary. The project runs it against the API in CI.
 */

import { randomUUID } from "node:crypto";

/** Retries of a transient failure (429, 503, a running twin, the network) before giving up. */
const MAX_RETRIES = 3;

/** A 7.5 t box truck (cm, kg); your integration sends its own fleet data. */
const VEHICLE = {
  name: "7.5 t box truck",
  kind: "rigid_truck",
  body_type: "box",
  interior: {
    length_cm: 610,
    width_cm: 245,
    height_cm: 240,
  },
  openings: [
    {
      wall: "rear",
      width_cm: 245,
      height_cm: 240,
    },
  ],
  weights: {
    gross_vehicle_weight_kg: 7490,
    tare_kg: 4800,
    payload_kg: 2690,
  },
  supports: [
    {
      label: "front",
      kind: "axle_group",
      x_cm: -120,
      max_load_kg: 3300,
      tare_load_kg: 2900,
      steering: true,
    },
    {
      label: "rear",
      kind: "axle_group",
      x_cm: 360,
      max_load_kg: 5500,
      tare_load_kg: 1900,
      driven: true,
    },
  ],
  equipment: {
    body_certification: "EN12642_XL",
  },
};

/** An error answer of the API; quote `requestId` when asking for support. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | undefined;

  /** Keep the parts of the error body. */
  constructor(status: number, code: string, message: string, requestId?: string) {
    super(`${status} ${code}: ${message}`);
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

/** Calls the API with one API key. */
export class Client {
  readonly baseUrl: URL;
  readonly apiKey: string;
  readonly timeoutMs: number;

  /** Use `baseUrl` (scheme and host; `https://` in production) and `apiKey`. */
  constructor(baseUrl: string, apiKey: string, timeoutMs = 30_000) {
    this.baseUrl = new URL(baseUrl);
    if (!["https:", "http:"].includes(this.baseUrl.protocol)) {
      throw new Error("TLO_API_URL must start with https:// or http://");
    }
    this.apiKey = apiKey;
    this.timeoutMs = timeoutMs;
  }

  /**
   * Send one request; retry transient failures with the same idempotency key.
   *
   * Retried after `Retry-After` (or 1 s): 429, 503, `409 idempotency_key_in_use` (the first try
   * of this request still runs) and network errors or timeouts. Throws {@link ApiError} for any
   * other error answer.
   */
  async request(
    method: string,
    path: string,
    body?: unknown,
    idempotencyKey?: string,
  ): Promise<Response> {
    const url = new URL(path, this.baseUrl);
    if (url.origin !== this.baseUrl.origin) {
      throw new Error(`refusing to send the API key to another origin: ${url.href}`);
    }
    const headers: Record<string, string> = {
      Authorization: `Bearer ${this.apiKey}`,
      Accept: "application/json",
    };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (idempotencyKey !== undefined) headers["Idempotency-Key"] = idempotencyKey;
    for (let attempt = 0; ; attempt += 1) {
      const last = attempt === MAX_RETRIES;
      let answer: Response;
      try {
        answer = await fetch(url, {
          method,
          headers,
          body: body === undefined ? undefined : JSON.stringify(body),
          redirect: "error", // a redirect would carry the API key to another address
          signal: AbortSignal.timeout(this.timeoutMs),
        });
      } catch (error) {
        if (last) throw error; // network error or timeout, retries used up
        await wait(null);
        continue; // the same request, with the same Idempotency-Key
      }
      if (answer.ok) return answer;
      const failure = await apiError(answer);
      const transient =
        answer.status === 429 || answer.status === 503 || failure.code === "idempotency_key_in_use";
      if (!transient || last) throw failure;
      await wait(answer.headers.get("Retry-After"));
    }
  }

  /** POST a new record with a fresh idempotency key (retries reuse it). */
  async create(path: string, body: unknown): Promise<Response> {
    return this.request("POST", path, body, randomUUID());
  }

  /** Every record of a paged list, following `rel="next"` links page by page. */
  async *pages<T>(path: string): AsyncGenerator<T> {
    let next: string | undefined = path;
    while (next !== undefined) {
      const answer = await this.request("GET", next);
      yield* (await answer.json()) as T[];
      next = /<([^>]+)>\s*;\s*rel="next"/.exec(answer.headers.get("Link") ?? "")?.[1];
    }
  }
}

/** Sleep `Retry-After` seconds (an HTTP date or anything else: 1 s), at most 60. */
async function wait(retryAfter: string | null): Promise<void> {
  const seconds = Number(retryAfter ?? "1");
  const waitS = Number.isFinite(seconds) ? Math.max(0, Math.min(seconds, 60)) : 1;
  await new Promise((resolve) => setTimeout(resolve, waitS * 1000));
}

/** The error of an answer; its body is always read, so the connection is freed. */
async function apiError(answer: Response): Promise<ApiError> {
  try {
    const { error } = (await answer.json()) as {
      error: { code: string; message: string; request_id?: string };
    };
    return new ApiError(answer.status, String(error.code), String(error.message), error.request_id);
  } catch {
    return new ApiError(answer.status, "unknown", answer.statusText);
  }
}

/** Create, retry, list and read an unknown vehicle; print what happened as JSON. */
async function main(): Promise<void> {
  const client = new Client(process.env.TLO_API_URL ?? "", process.env.TLO_API_KEY ?? "");
  const vehicle = VEHICLE;
  const run = randomUUID().slice(0, 8);

  // A retry with the same key returns the first answer: no second vehicle is created.
  const key = randomUUID();
  const body = { vehicle: { ...vehicle, name: `Sample ${run} A` } };
  const first = (await (await client.request("POST", "/v1/vehicles", body, key)).json()) as {
    id: string;
  };
  const retry = await client.request("POST", "/v1/vehicles", body, key);
  const retried = (await retry.json()) as { id: string };
  for (const letter of ["B", "C"]) {
    await client.create("/v1/vehicles", {
      vehicle: { ...vehicle, name: `Sample ${run} ${letter}` },
    });
  }

  const listed: string[] = [];
  for await (const v of client.pages<{ vehicle: { name: string } }>("/v1/vehicles?limit=2")) {
    if (v.vehicle.name.startsWith(`Sample ${run}`)) listed.push(v.vehicle.name);
  }
  let missing: string | null = null;
  try {
    await client.request("GET", `/v1/vehicles/${randomUUID()}`);
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    missing = error.code;
  }
  console.log(
    JSON.stringify({
      created: first.id,
      retried: retried.id,
      replayed: retry.headers.get("Idempotent-Replayed"),
      listed: listed.sort(),
      missing,
    }),
  );
}

// Run only as a script, not when imported (Node.js 24.2+).
if (import.meta.main) {
  await main();
}
