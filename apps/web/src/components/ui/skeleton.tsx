import { cn } from "../../lib/utils";

/** Props of {@link Skeleton}. */
export interface SkeletonProps {
  /** Size classes matching the content that will replace it, e.g. `"h-4 w-40"`. */
  className?: string;
}

/**
 * Placeholder in the shape of content that is loading. It is hidden from screen readers: the
 * region around it carries `aria-busy` and a status text.
 *
 * @param props - Size classes.
 * @returns The placeholder.
 */
export function Skeleton({ className }: SkeletonProps) {
  return (
    <div
      aria-hidden="true"
      className={cn("animate-pulse rounded-md bg-muted motion-reduce:animate-none", className)}
    />
  );
}
