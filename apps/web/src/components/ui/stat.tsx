import type { ReactNode } from "react";

import { cn } from "../../lib/utils";

/** Props of {@link Stat}. */
export interface StatProps {
  /** What the figure is, e.g. "Payload used". */
  label: string;
  /** The formatted figure with its unit. */
  value: string;
  /** Comparison or limit, e.g. "of 24,000 kg". */
  detail?: string;
  /** A `Badge` saying whether the figure is fine. */
  status?: ReactNode;
  /** Smaller figure for the top bar. */
  compact?: boolean;
}

/**
 * A key figure (KPI) with tabular digits.
 *
 * @param props - Label, figure, detail, status and size.
 * @returns The figure as a one-entry description list.
 */
export function Stat({ label, value, detail, status, compact = false }: StatProps) {
  return (
    <dl className={compact ? "space-y-0.5" : "space-y-1"}>
      <dt className={cn("text-muted-foreground", compact ? "text-xs" : "text-sm")}>{label}</dt>
      <dd className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className={cn("font-semibold tracking-tight", compact ? "text-base" : "text-2xl")}>
          {value}
        </span>
        {detail && <span className="inline-block text-sm text-muted-foreground">{detail}</span>}
        {status}
      </dd>
    </dl>
  );
}
