/** What the browser window allows, as React state. */
import { useCallback, useState, useSyncExternalStore } from "react";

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

/**
 * Size of an element on the screen.
 *
 * @returns A callback ref for the element and its size in px, `null` until it is measured.
 */
export function useElementSize(): [
  (element: Element | null) => (() => void) | undefined,
  { width: number; height: number } | null,
] {
  const [size, setSize] = useState<{ width: number; height: number } | null>(null);
  const ref = useCallback((element: Element | null) => {
    if (element === null) {
      return undefined;
    }
    const observer = new ResizeObserver(([entry]) => {
      if (entry !== undefined) {
        setSize({ width: entry.contentRect.width, height: entry.contentRect.height });
      }
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, []);
  return [ref, size];
}
