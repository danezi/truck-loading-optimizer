/** What the browser window allows, as React state. */
import { useCallback, useSyncExternalStore } from "react";

/** Wide enough for the load list, the view and the details side by side. */
export const WORKSPACE_QUERY = "(min-width: 1024px) and (min-height: 560px)";

/**
 * Whether a media query matches, updated when it changes.
 *
 * @param query - The media query.
 * @returns `true` while it matches.
 */
export function useMediaQuery(query: string): boolean {
  const subscribe = useCallback(
    (onChange: () => void) => {
      const media = window.matchMedia(query);
      media.addEventListener("change", onChange);
      return () => {
        media.removeEventListener("change", onChange);
      };
    },
    [query],
  );
  return useSyncExternalStore(subscribe, () => window.matchMedia(query).matches);
}

function subscribeResize(onChange: () => void): () => void {
  window.addEventListener("resize", onChange);
  return () => {
    window.removeEventListener("resize", onChange);
  };
}

/**
 * Width of the browser window.
 *
 * @returns The width in px, updated when it changes.
 */
export function useWindowWidth(): number {
  return useSyncExternalStore(subscribeResize, () => window.innerWidth);
}
