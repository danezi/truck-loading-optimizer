/**
 * A stub API for the screens of fleet, articles and load lists. Its answers were written by
 * tools/web/master_data_fixture.py with the API's own code and are checked there.
 *
 * Unit tests, stories and end-to-end tests share it: no imports, so that Playwright can load it.
 */

// The parts of the fixture the stub looks into; everything else is passed on as it is.
export interface MasterData {
  sites: readonly { id: string; name: string }[];
  catalogue: readonly unknown[];
  items: readonly unknown[];
  vehicles: readonly { id: string }[];
  articles: readonly { id: string }[];
  lists: readonly {
    id: string;
    load_list: { name: string; lines: readonly { quantity: number }[] };
  }[];
  files: {
    tour: { content: string; answer: unknown };
    removal: { content: string; answer: unknown };
    wrong: { content: string; details: readonly unknown[] };
  };
  exchanges: readonly { path: string; lines: readonly string[]; answer: unknown }[];
}

// A request as the stub sees it: the path without the base address, the body as text.
export interface StubRequest {
  method: string;
  path: string;
  body: string;
}

// An answer; `body` undefined for one without content.
export interface StubAnswer {
  status: number;
  body: unknown;
}

const ok = (body: unknown, status = 200): StubAnswer => ({ status, body });
const refused = (status: number, code: string, details: readonly unknown[] = []): StubAnswer => ({
  status,
  body: { error: { code, message: code, details } },
});

function imported({ files }: MasterData, body: string): StubAnswer {
  const same = (file: { content: string }) => file.content.trim() === body.trim();
  if (same(files.wrong)) {
    return refused(422, "validation_error", files.wrong.details);
  }
  const file = [files.tour, files.removal].find(same);
  return file ? ok(file.answer) : refused(415, "unknown_file");
}

// The completion and the check of a list are found by the lines they are about.
function judged({ exchanges }: MasterData, path: string, body: string): StubAnswer {
  const asked = JSON.parse(body) as Record<string, readonly { id: string }[] | undefined>;
  const lines = (asked.drafts ?? asked.lines ?? []).map(({ id }) => id).join();
  const known = exchanges.find((e) => e.path === path && e.lines.join() === lines);
  return known ? ok(known.answer) : refused(422, `unknown_lines ${lines}`);
}

// The answer to a request, or `undefined` when the stub knows nothing about it.
export function masterDataAnswer(data: MasterData, request: StubRequest): StubAnswer | undefined {
  const { method, path, body } = request;
  const saved = ok({ id: "00000000-0000-4000-8000-000000000999", findings: [] }, 201);
  const collections: Readonly<Record<string, readonly { id: string }[]>> = {
    "/v1/vehicles": data.vehicles,
    "/v1/articles": data.articles,
    "/v1/load-lists": data.lists,
  };
  switch (`${method} ${path}`) {
    case "GET /v1/sites":
      return ok(data.sites);
    case "GET /v1/catalogue":
      return ok(data.catalogue);
    case "GET /v1/items":
      return ok(data.items);
    case "GET /v1/load-lists":
      return ok(
        data.lists.map(({ id, load_list: { name, lines } }) => ({
          id,
          name,
          lines: lines.length,
          units: lines.reduce((sum, { quantity }) => sum + quantity, 0),
        })),
      );
    case "POST /v1/load-lists/import":
      return imported(data, body);
    case "POST /v1/load-lists/complete":
    case "POST /v1/load-lists/check":
      return judged(data, path, body);
    case "POST /v1/vehicles/from-catalogue":
      return saved;
  }
  const collection = collections[path];
  if (collection) {
    return method === "POST" ? saved : ok(collection);
  }
  const [, base, id, action] = /^(\/v1\/[a-z-]+)\/([^/]+)(?:\/(archive))?$/.exec(path) ?? [];
  const record = collections[base ?? ""]?.find((r) => r.id === id);
  if (record === undefined) {
    return undefined;
  }
  return method === "GET" ? ok(record) : action ? ok(undefined, 204) : { ...saved, status: 200 };
}
