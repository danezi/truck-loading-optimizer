/** The keys and webhooks stub as `fetch`, over the master-data stub, for unit tests and stories. */
import { dataServer, type SentRequest } from "./data-server";
import { integrationsAnswer, integrationsState, type IntegrationsState } from "./integrations";
import { json } from "./plans";

/**
 * A stub API that answers the keys and webhooks routes from `state`, everything else as
 * {@link dataServer} does.
 *
 * @param state - What the stub holds; the requests change it.
 * @param sent - Collects what the app asked for.
 * @returns The stub as `fetch`.
 */
export function integrationsServer(
  state: IntegrationsState = integrationsState(),
  sent: SentRequest[] = [],
): typeof fetch {
  const rest = dataServer({}, sent);
  return async (input) => {
    const request = input instanceof Request ? input : new Request(String(input));
    const { pathname: path } = new URL(request.url);
    const body = await request.clone().text();
    const answer = integrationsAnswer(state, { method: request.method, path, body });
    if (answer === undefined) {
      return rest(request);
    }
    sent.push({
      method: request.method,
      path,
      body: body === "" ? body : (JSON.parse(body) as unknown),
      token: request.headers.get("Authorization"),
    });
    return answer.status === 204
      ? new Response(null, { status: 204 })
      : json(answer.body, answer.status);
  };
}
