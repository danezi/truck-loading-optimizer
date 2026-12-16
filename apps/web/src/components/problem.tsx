import { CircleX, CloudOff, LockKeyhole, SearchX, type LucideIcon } from "lucide-react";
import { useLayoutEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import { problemKind, type ProblemKind } from "../api/problem";
import { MAIN_ID } from "../app/shell-context";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { EmptyState } from "./ui/empty-state";

const ICONS: Readonly<Record<ProblemKind, LucideIcon>> = {
  signIn: LockKeyhole,
  notFound: SearchX,
  offline: CloudOff,
  failed: CircleX,
};

// The button goes when the content arrives; without this its focus would be lost.
function useFocusHandover() {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const element = ref.current;
    return () => {
      if (element?.contains(document.activeElement)) {
        document.getElementById(MAIN_ID)?.focus();
      }
    };
  }, []);
  return ref;
}

/** Props of {@link StaleNote}. */
export interface StaleNoteProps {
  /** Says that there is no connection and what is shown instead. */
  title: string;
  /** Asks again. */
  onRetry: () => void;
  /** Whether it is asking right now. */
  retrying: boolean;
}

/**
 * Shown above content that was loaded before the connection was lost (NF-04).
 *
 * @param props - Text and how to try again.
 * @returns The note.
 */
export function StaleNote({ title, onRetry, retrying }: StaleNoteProps) {
  const { t } = useTranslation();
  return (
    <Alert
      tone="warning"
      title={title}
      action={
        <Button variant="secondary" onClick={onRetry} loading={retrying}>
          {t("problem.retry")}
        </Button>
      }
    />
  );
}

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
  const ref = useFocusHandover();
  return (
    <div ref={ref} role="alert">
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
