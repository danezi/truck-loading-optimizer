import type { ReactNode } from "react";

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
}

/**
 * A key figure (KPI) with tabular digits.
 *
 * @param props - Label, figure, detail and status.
 * @returns The figure as a one-entry description list.
 */
export function Stat({ label, value, detail, status }: StatProps) {
  return (
    <dl className="space-y-1">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="text-2xl font-semibold tracking-tight">{value}</span>
        {detail && <span className="text-sm text-muted-foreground">{detail}</span>}
        {status}
      </dd>
    </dl>
  );
}
