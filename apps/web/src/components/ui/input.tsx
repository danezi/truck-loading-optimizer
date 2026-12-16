import type { ComponentProps } from "react";

import { cn } from "../../lib/utils";

/**
 * Single-line text or number input. Use it inside a `Field`, which labels it.
 *
 * @param props - Native input props.
 * @returns The styled input.
 */
export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn("form-control", className)} {...props} />;
}
