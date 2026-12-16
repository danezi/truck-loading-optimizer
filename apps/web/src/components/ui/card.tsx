import type { ComponentProps } from "react";

import { cn } from "../../lib/utils";

/**
 * A surface that groups related content.
 *
 * @param props - Native div props.
 * @returns The card.
 */
export function Card({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      className={cn(
        "rounded-lg border border-border bg-surface p-4 text-surface-foreground",
        className,
      )}
      {...props}
    />
  );
}
