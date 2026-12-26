/** Failed requests, sorted by what the user can do about them (CLAUDE.md 2.5). */
import type { components } from "./schema";

/** What went wrong, from the user's point of view. */
export type ProblemKind = "notFound" | "offline" | "failed";

/** One thing the server says is wrong, with the place in the request. */
export type FieldError = components["schemas"]["FieldError"];

/** The server answered with an error. */
export class ApiProblem extends Error {
  /** HTTP status of the answer. */
  readonly status: number;
  /** What exactly is wrong, when the server says so. */
  readonly details: readonly FieldError[];
  /** The server's own sentence, in English, e.g. "at most 20 active webhooks"; `""` if none. */
  readonly reason: string;

  /**
   * Keep the status and the details of an error answer.
   *
   * @param status - HTTP status.
   * @param details - What exactly is wrong.
   * @param reason - The server's message, in English.
   */
  constructor(status: number, details: readonly FieldError[] = [], reason = "") {
    super(`the API answered ${String(status)}`);
    this.name = "ApiProblem";
    this.status = status;
    this.details = details;
    this.reason = reason;
  }
}

function isFieldError(value: unknown): value is FieldError {
  return (
    typeof value === "object" &&
    value !== null &&
    "path" in value &&
    typeof value.path === "string" &&
    "message" in value &&
    typeof value.message === "string"
  );
}

// The error object of the body, as far as it has the documented shape (a proxy may answer
// anything).
function errorOf(body: unknown): object | null {
  const error = typeof body === "object" && body !== null && "error" in body ? body.error : null;
  return typeof error === "object" && error !== null ? error : null;
}

function detailsOf(body: unknown): FieldError[] {
  const error = errorOf(body);
  const details = error !== null && "details" in error ? error.details : null;
  return Array.isArray(details) ? details.filter(isFieldError) : [];
}

// At most one short line: a proxy's HTML page is no reason.
function reasonOf(body: unknown): string {
  const error = errorOf(body);
  const message = error !== null && "message" in error ? error.message : null;
  return typeof message === "string" && message.length <= 200 && !message.includes("<")
    ? message
    : "";
}

/**
 * The data of an answer.
 *
 * @param answer - What the API client returned.
 * @param answer.data - The body of a good answer.
 * @param answer.error - The body of a refusal.
 * @param answer.response - The answer itself.
 * @returns The data; `undefined` for an answer without content (204).
 * @throws {ApiProblem} If the server refused.
 */
export function answered<T>(answer: {
  data?: T | undefined;
  error?: unknown;
  response: Response;
}): T {
  if (!answer.response.ok) {
    throw new ApiProblem(answer.response.status, detailsOf(answer.error), reasonOf(answer.error));
  }
  return answer.data as T;
}

/**
 * Sort an error of a query.
 *
 * @param error - What the query threw.
 * @returns `notFound` for a missing or hidden record, `offline` when no answer came, else `failed`.
 */
export function problemKind(error: unknown): ProblemKind {
  if (error instanceof ApiProblem) {
    // 403 and 422 (not a plan number): for this user there is nothing at this address.
    return [403, 404, 422].includes(error.status) ? "notFound" : "failed";
  }
  // fetch rejects with a TypeError without a connection, the client's timeout with a DOMException.
  return error instanceof TypeError || error instanceof DOMException ? "offline" : "failed";
}

/**
 * Whether a query is worth a second try at once.
 *
 * @param failures - Failed tries so far.
 * @param error - The last error.
 * @returns `true` once, and only when no answer came or the server was overloaded.
 */
export function retryOnce(failures: number, error: unknown): boolean {
  const noAnswer =
    error instanceof ApiProblem ? error.status >= 500 : problemKind(error) === "offline";
  return failures < 1 && noAnswer;
}

/** How often the server is asked again by itself while it does not answer (ms). */
const RETRY_MS = 30_000;

/** Options of every query: one more try at once, then every 30 s while there is no connection. */
export const ASK_AGAIN = {
  retry: retryOnce,
  refetchInterval: (query: { state: { error: unknown } }) =>
    query.state.error !== null && problemKind(query.state.error) === "offline" ? RETRY_MS : false,
} as const;
