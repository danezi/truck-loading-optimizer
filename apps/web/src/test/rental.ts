/** The rental fixture (written by tools/web/rental_fixture.py) and a stub server for its flow. */
import type { components } from "../api/schema";
import type { PlanAnswer } from "../features/plan/model";
import type { RentalAnswer } from "../features/rental/rental";
import fixture from "./fixtures/rental.json";
import { json } from "./plans";

/** What the API answers about a removal and three rental vehicles. */
export const RENTAL = fixture as unknown as {
  vehicles: components["schemas"]["VehicleOut"][];
  list: components["schemas"]["StoredList"];
  rental: RentalAnswer;
  plan: PlanAnswer;
};

/** A request the stub received. */
export interface Sent {
  method: string;
  path: string;
  body: unknown;
}

/**
 * Answer the rental flow: the list, the vehicles, the rental question and the stored plan.
 *
 * @param sent - Receives every request with its body.
 * @param rental - The answer to the rental question.
 * @param plan - The plan stored for the chosen vehicle.
 * @returns A fetch stub.
 */
export function rentalServer(
  sent: Sent[] = [],
  rental: unknown = RENTAL.rental,
  plan: PlanAnswer = RENTAL.plan,
): typeof fetch {
  const { list, vehicles } = RENTAL;
  const summary = {
    id: list.id,
    name: list.load_list.name,
    lines: list.load_list.lines.length,
    units: list.load_list.lines.reduce((sum, line) => sum + line.quantity, 0),
  };
  const answers: Record<string, unknown> = {
    "GET /v1/load-lists": [summary],
    [`GET /v1/load-lists/${list.id}`]: list,
    "GET /v1/vehicles": vehicles,
    "POST /v1/rental": rental,
    "POST /v1/plans": plan,
    [`GET /v1/plans/${plan.id}`]: plan,
  };
  return async (input, init) => {
    const request = input instanceof Request ? input : new Request(String(input), init);
    const { pathname } = new URL(request.url);
    if (pathname === "/health") {
      return json({ status: "ok", version: "9.9.9", components: [] });
    }
    const text = request.method === "POST" ? await request.text() : "";
    sent.push({ method: request.method, path: pathname, body: text ? JSON.parse(text) : null });
    const key = `${request.method} ${pathname}`;
    return key in answers
      ? json(answers[key], key === "POST /v1/plans" ? 201 : 200)
      : json({ error: { code: "not_found", message: "no", details: [] } }, 404);
  };
}
