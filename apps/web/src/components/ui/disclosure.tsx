import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";

/** Props of {@link Disclosure}. */
export interface DisclosureProps {
  /** Always visible; opens and closes the rest. */
  summary: string;
  /** What is shown when it is open. */
  children: ReactNode;
}

/**
 * Details that only some users need, closed at first. A native `details` element: it works with
 * the keyboard, and the browser's search finds and opens what is inside.
 *
 * @param props - The summary and the details.
 * @returns The disclosure.
 */
export function Disclosure({ summary, children }: DisclosureProps) {
  return (
    <details className="group text-sm">
      <summary className="focus-ring flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-md font-medium [&::-webkit-details-marker]:hidden">
        <ChevronRight
          aria-hidden="true"
          className="size-4 shrink-0 transition-transform duration-[var(--duration-fast)] ease-standard group-open:rotate-90"
        />
        {summary}
      </summary>
      {children}
    </details>
  );
}
