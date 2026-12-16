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

/**
 * Start a label from the data with a capital letter, e.g. "front" in the vehicle data.
 *
 * @param text - The label.
 * @param locale - Language tag for the rules of the language.
 * @returns For example `"Front"`.
 */
export function capitalised(text: string, locale: string): string {
  return text.charAt(0).toLocaleUpperCase(locale) + text.slice(1);
}
