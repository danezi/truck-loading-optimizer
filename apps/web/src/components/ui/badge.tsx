import type { ReactNode } from "react";

import { cn } from "../../lib/utils";
import { TONES, type Tone } from "./tone";

/** Props of {@link Badge}. */
export interface BadgeProps {
  /** Meaning of the status; `neutral` has no icon. */
  tone?: Tone | "neutral";
  /** Short text that names the status ("Near limit: 99.8 %", not "99.8 %"). */
  children: ReactNode;
}

/**
 * Short status of an item, e.g. "Axles OK". Icon and text, never colour alone.
 *
 * @param props - Tone and text.
 * @returns The badge.
 */
export function Badge({ tone = "neutral", children }: BadgeProps) {
  const style = tone === "neutral" ? null : TONES[tone];
  const Icon = style?.icon;
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center gap-1 rounded-full border bg-surface px-2 text-xs font-medium whitespace-nowrap",
        style ? [style.text, style.border] : "border-input text-surface-foreground",
      )}
    >
      {Icon && <Icon aria-hidden="true" className="size-3.5 shrink-0" />}
      {children}
    </span>
  );
}
