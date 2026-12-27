import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

/** Props of {@link EmptyState}. */
export interface EmptyStateProps {
  /** Decorative icon. */
  icon: LucideIcon;
  /** What is missing. */
  title: string;
  /** Why, and what to do. */
  body: string;
  /** The button that fills the void, e.g. "Create a load plan". */
  action?: ReactNode;
}

/**
 * Shown instead of a list or view without content (nothing yet, no match, offline).
 *
 * @param props - Icon, texts and action.
 * @returns The empty state.
 */
export function EmptyState({ icon: Icon, title, body, action }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-lg border border-dashed border-border bg-surface px-6 py-16 text-center">
      <Icon aria-hidden="true" className="size-10 text-muted-foreground" />
      <h2 className="text-lg font-medium">{title}</h2>
      <p className="max-w-md text-sm text-balance text-muted-foreground">{body}</p>
      {action && <div className="flex flex-wrap justify-center gap-3 pt-2">{action}</div>}
    </div>
  );
}
