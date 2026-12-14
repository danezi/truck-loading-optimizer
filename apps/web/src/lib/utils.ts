import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/**
 * Join class names and resolve conflicting Tailwind classes (the shadcn/ui helper).
 *
 * @param inputs - Class names, arrays or condition maps.
 * @returns One class string where a later Tailwind class wins over an earlier conflicting one.
 */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
