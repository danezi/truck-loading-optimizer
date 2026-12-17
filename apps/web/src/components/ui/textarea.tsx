import type { ComponentProps } from "react";

import { cn } from "../../lib/utils";

/**
 * Text of several lines. Use it inside a `Field`, which labels it.
 *
 * @param props - Native textarea props.
 * @returns The styled text area.
 */
export function Textarea({ className, rows = 3, ...props }: ComponentProps<"textarea">) {
  return <textarea rows={rows} className={cn("form-control h-auto py-2", className)} {...props} />;
}
