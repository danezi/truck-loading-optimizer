/** The master-data stub as `fetch`, for unit tests and stories. */
import type { StoredArticle } from "../features/articles/queries";
import type { CatalogEntry } from "../features/fleet/vehicle";
import type { StoredVehicle } from "../features/fleet/queries";
import type { Completion, LoadList } from "../features/lists/list";
import fixture from "./fixtures/master-data.json";
import { masterDataAnswer, type MasterData } from "./master-data";
import { json, PLAN_LIST } from "./plans";

interface Typed extends MasterData {
  catalogue: readonly CatalogEntry[];
  vehicles: readonly [StoredVehicle];
  articles: readonly [StoredArticle, StoredArticle];
  lists: readonly [{ id: string; load_list: LoadList; findings: Completion["findings"] }];
  files: {
    tour: { content: string; answer: Completion };
    removal: { content: string; answer: Completion };
    wrong: MasterData["files"]["wrong"];
  };
}

// Written by tools/web/master_data_fixture.py from the API's own models and checked there.
export const DATA = fixture as unknown as Typed;

// A request the stub received.
export interface SentRequest {
  method: string;
  path: string;
  body: unknown;
  token: string | null;
}

// What to answer instead of the fixture, by "METHOD /path".
export type Answers = Readonly<
  Record<string, (body: string) => Response | Promise<Response> | undefined>
>;

// A stub API; `sent` collects what the app asked for.
export function dataServer(answers: Answers = {}, sent: SentRequest[] = []): typeof fetch {
  return async (input) => {
    const request = input instanceof Request ? input : new Request(String(input));
    const { pathname: path } = new URL(request.url);
    const { method } = request;
    const body = await request.text();
    const isJson = request.headers.get("Content-Type")?.includes("json") === true;
    sent.push({
      method,
      path,
      body: isJson && body !== "" ? (JSON.parse(body) as unknown) : body,
      token: request.headers.get("Authorization"),
    });
    const own = await answers[`${method} ${path}`]?.(body);
    if (own) {
      return own;
    }
    if (path === "/health") {
      return json({ status: "ok", version: "9.9.9", components: [] });
    }
    if (path === "/v1/plans") {
      return json(PLAN_LIST);
    }
    const answer = masterDataAnswer(DATA, { method, path, body });
    if (answer === undefined) {
      return problem(404);
    }
    return answer.status === 204
      ? new Response(null, { status: 204 })
      : json(answer.body, answer.status);
  };
}

// An error answer of the API.
export function problem(
  status: number,
  details: readonly { path: string; message: string }[] = [],
): Response {
  const listed = details.map((detail) => ({ ...detail, type: "value_error" }));
  return json({ error: { code: "x", message: "x", details: listed } }, status);
}
