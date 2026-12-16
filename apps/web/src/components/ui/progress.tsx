import { Progress as Primitive } from "radix-ui";
import { useId } from "react";

/** Props of {@link Progress}. */
export interface ProgressProps {
  /** What is measured, e.g. "Computing the plan". */
  label: string;
  /** Progress from 0 to 100 (values outside are limited), or `null` while it is unknown. */
  value: number | null;
  /** The value as formatted text, e.g. "42 %". */
  valueText?: string;
}

/**
 * Progress of a running task, with its label and figure. Not for payload or axle loads: the bar
 * ends at 100 %, so an overload would look like a full but legal load.
 *
 * @param props - Label and value.
 * @returns The progress bar.
 */
export function Progress({ label, value, valueText }: ProgressProps) {
  const id = useId();
  const percent = value === null ? null : Math.min(100, Math.max(0, value));
  return (
    <div className="space-y-2">
      <div className="flex justify-between gap-4 text-sm">
        <span id={id}>{label}</span>
        {valueText && <span className="font-medium">{valueText}</span>}
      </div>
      <Primitive.Root
        aria-labelledby={id}
        value={percent}
        {...(valueText ? { getValueLabel: () => valueText } : {})}
        className="h-2 overflow-hidden rounded-full bg-muted outline outline-input"
      >
        <Primitive.Indicator
          className={
            "h-full rounded-full bg-primary transition-[width] duration-[var(--duration-slow)] ease-standard " +
            // Unknown progress must never look like 100 %: a short bar that travels, or a pale
            // full bar when motion is reduced.
            "data-[state=indeterminate]:w-1/3 data-[state=indeterminate]:animate-travel " +
            "motion-reduce:data-[state=indeterminate]:w-full motion-reduce:data-[state=indeterminate]:animate-none " +
            "motion-reduce:data-[state=indeterminate]:opacity-30"
          }
          {...(percent === null ? {} : { style: { width: `${String(percent)}%` } })}
        />
      </Primitive.Root>
    </div>
  );
}
