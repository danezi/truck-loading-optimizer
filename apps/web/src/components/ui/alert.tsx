import type { ReactNode } from "react";

import { cn } from "../../lib/utils";
import { TONES, type Tone } from "./tone";

/** Props of {@link Alert}. */
export interface AlertProps {
  /** Meaning of the message. */
  tone: Tone;
  /** What happened, in one line. */
  title: string;
  /** Details: why, and what to do next. */
  children?: ReactNode;
  /** A button that helps to recover, e.g. "Try again". */
  action?: ReactNode;
}

/**
 * A message in the page. Errors interrupt the screen reader; the others, also standing
 * warnings such as "3 weights are estimated", are announced politely.
 *
 * @param props - Tone, title, details and action.
 * @returns The alert.
 */
export function Alert({ tone, title, children, action }: AlertProps) {
  const { icon: Icon, text, border } = TONES[tone];
  return (
    <div
      role={tone === "danger" ? "alert" : "status"}
      className={cn("flex items-start gap-3 rounded-lg border border-l-4 bg-surface p-4", border)}
    >
      <Icon aria-hidden="true" className={cn("mt-0.5 size-5 shrink-0", text)} />
      <div className="min-w-0 flex-1 space-y-1 text-sm">
        <p className="font-medium">{title}</p>
        {children && <div className="text-muted-foreground">{children}</div>}
        {action && <div className="pt-2">{action}</div>}
      </div>
    </div>
  );
}
