import { ChevronDown } from "lucide-react";
import type { ComponentProps } from "react";

import { cn } from "../../lib/utils";

/**
 * Choice from a list. A native select on purpose (ADR-0035): phones and loading-bay tablets open
 * their own large picker, which works with gloves. Use it inside a `Field`, which labels it.
 *
 * @param props - Native select props; the options are its children.
 * @returns The styled select.
 */
export function Select({ className, children, ...props }: ComponentProps<"select">) {
  return (
    <div className="relative">
      <select className={cn("form-control appearance-none pr-10", className)} {...props}>
        {children}
      </select>
      <ChevronDown
        aria-hidden="true"
        className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-muted-foreground"
      />
    </div>
  );
}
