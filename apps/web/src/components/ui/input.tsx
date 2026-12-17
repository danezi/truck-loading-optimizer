import { useId, type ComponentProps } from "react";

import { cn } from "../../lib/utils";

/** Props of {@link Input}: a native input, with a unit if it takes a measurement. */
export type InputProps = ComponentProps<"input"> & {
  /** Unit shown at the end, e.g. "cm"; read out after the label. */
  unit?: string;
};

/**
 * Single-line text or number input. Use it inside a `Field`, which labels it.
 *
 * @param props - Native input props and the unit.
 * @returns The styled input.
 */
export function Input({ className, unit, ...props }: InputProps) {
  const unitId = useId();
  if (unit === undefined) {
    return <input className={cn("form-control", className)} {...props} />;
  }
  const described = [unitId, props["aria-describedby"]].filter(Boolean).join(" ");
  return (
    <div className="relative">
      <input
        {...props}
        aria-describedby={described}
        className={cn("form-control pr-10 text-right", className)}
      />
      <span
        id={unitId}
        className="pointer-events-none absolute inset-y-0 right-3 grid place-items-center text-sm text-muted-foreground"
      >
        {unit}
      </span>
    </div>
  );
}
