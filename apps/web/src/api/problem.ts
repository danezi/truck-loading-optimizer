/** Failed requests, sorted by what the user can do about them (CLAUDE.md 2.5). */

/** What went wrong, from the user's point of view. */
export type ProblemKind = "signIn" | "notFound" | "offline" | "failed";

/** The server answered with an error. */
export class ApiProblem extends Error {
  /** HTTP status of the answer. */
  readonly status: number;

  /**
   * Keep the status of an error answer.
   *
   * @param status - HTTP status.
   */
  constructor(status: number) {
    super(`the API answered ${String(status)}`);
    this.name = "ApiProblem";
    this.status = status;
  }
}

/**
 * Sort an error of a query.
 *
 * @param error - What the query threw.
 * @returns `signIn` for 401, `notFound` for a missing or hidden record, `offline` when no answer
 *   came, else `failed`.
 */
export function problemKind(error: unknown): ProblemKind {
  if (error instanceof ApiProblem) {
    if (error.status === 401) {
      return "signIn";
    }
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
