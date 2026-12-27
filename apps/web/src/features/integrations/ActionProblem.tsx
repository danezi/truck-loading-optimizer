import { useTranslation } from "react-i18next";

import { ApiProblem, problemKind, type FieldError } from "../../api/problem";
import { Alert } from "../../components/ui/alert";
import { webhooksOff } from "./queries";

/** Props of {@link ActionProblem}. */
export interface ActionProblemProps {
  /** What the request threw, or `null`. */
  error: unknown;
  /**
   * The request creates a key or a secret: without an answer it may have happened all the same,
   * and the note says how to find out.
   */
  creates?: boolean;
  /** The server's details still to show; a form passes those that none of its fields shows. */
  details?: readonly FieldError[];
}

/**
 * Why an action on a key or a webhook failed and what to do (CLAUDE.md 2.5).
 *
 * A refusal (409, 422) shows the server's own reason, e.g. "at most 20 active webhooks", in
 * English and introduced as the server's words: the limits and the address rules are the
 * server's, and repeating them here could drift.
 *
 * @param props - The error, whether the request creates something, and the details to show.
 * @returns The message, or nothing.
 */
export function ActionProblem({ error, creates = false, details }: ActionProblemProps) {
  const { t } = useTranslation();
  if (error === null || error === undefined) {
    return null;
  }
  const status = error instanceof ApiProblem ? error.status : null;
  const kind =
    status === 401
      ? "signedOut"
      : status === 403
        ? "forbidden"
        : status === 404
          ? "gone"
          : webhooksOff(error)
            ? "notConfigured"
            : status !== null && status < 500
              ? "refused"
              : problemKind(error) === "offline"
                ? "offline"
                : "failed";
  const reasons =
    error instanceof ApiProblem
      ? [error.reason, ...(details ?? error.details).map((detail) => detail.message)].filter(
          Boolean,
        )
      : [];
  return (
    <Alert tone="danger" title={t(`integrations.problem.${kind}`)}>
      {kind === "refused" && reasons.length > 0 && (
        <>
          <p>{t("integrations.problem.serverSays")}</p>
          <ul className="list-disc space-y-1 pl-4">
            {reasons.map((reason, index) => (
              <li key={`${String(index)} ${reason}`} lang="en" className="break-words">
                {reason}
              </li>
            ))}
          </ul>
        </>
      )}
      {creates && (kind === "offline" || kind === "failed") && (
        <p>{t("integrations.problem.unsure")}</p>
      )}
    </Alert>
  );
}
