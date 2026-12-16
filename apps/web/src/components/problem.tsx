import { CircleX, CloudOff, LockKeyhole, SearchX, type LucideIcon } from "lucide-react";
import { useTranslation } from "react-i18next";

import { problemKind, type ProblemKind } from "../api/problem";
import { Button } from "./ui/button";
import { EmptyState } from "./ui/empty-state";

const ICONS: Readonly<Record<ProblemKind, LucideIcon>> = {
  signIn: LockKeyhole,
  notFound: SearchX,
  offline: CloudOff,
  failed: CircleX,
};

/** Props of {@link Problem}. */
export interface ProblemProps {
  /** What the query threw. */
  error: unknown;
  /** Asks again. */
  onRetry: () => void;
  /** Whether it is asking right now. */
  retrying: boolean;
}

/**
 * Shown instead of content that could not be loaded: what happened and what to do (CLAUDE.md 8c).
 *
 * @param props - The error and how to try again.
 * @returns The message, announced by screen readers.
 */
export function Problem({ error, onRetry, retrying }: ProblemProps) {
  const { t } = useTranslation();
  const kind = problemKind(error);
  return (
    <div role="alert">
      <EmptyState
        icon={ICONS[kind]}
        title={t(`problem.${kind}Title`)}
        body={t(`problem.${kind}Body`)}
        // Asking again changes nothing when signed out or when there is no such plan.
        {...(kind === "offline" || kind === "failed"
          ? {
              action: (
                <Button onClick={onRetry} loading={retrying}>
                  {t("problem.retry")}
                </Button>
              ),
            }
          : {})}
      />
    </div>
  );
}
