import { useTranslation } from "react-i18next";

import { ApiProblem, problemKind } from "../../api/problem";
import { Alert } from "../../components/ui/alert";

/**
 * Why an action on a key or a webhook failed and what to do (CLAUDE.md 2.5).
 *
 * A refusal (409, 422) shows the server's own reason, e.g. "at most 20 active webhooks", in
 * English: the limits and the address rules are the server's, and repeating them here could drift.
 *
 * @param props - What the request threw, or `null`.
 * @returns The message, or nothing.
 */
export function ActionProblem({ error }: { error: unknown }) {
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
          : status === 503
            ? "notConfigured"
            : status !== null && status < 500
              ? "refused"
              : problemKind(error) === "offline"
                ? "offline"
                : "failed";
  const reasons =
    error instanceof ApiProblem
      ? [error.reason, ...error.details.map((detail) => detail.message)].filter(Boolean)
      : [];
  return (
    <Alert tone="danger" title={t(`integrations.problem.${kind}`)}>
      {kind === "refused" && reasons.length > 0 && (
        <ul className="list-disc space-y-1 pl-4">
          {reasons.map((reason) => (
            <li key={reason} lang="en" className="break-words">
              {reason}
            </li>
          ))}
        </ul>
      )}
    </Alert>
  );
}
