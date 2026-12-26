/** The current time for a screen that shows states which change with it. */
import { useEffect, useState } from "react";

/**
 * The time now, renewed every `everyMs`, so that a key shown as valid turns expired while the page
 * stays open.
 *
 * @param everyMs - How often it is renewed (ms).
 * @returns Milliseconds since 1970.
 */
export function useNow(everyMs = 60_000): number {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => {
      setNow(Date.now());
    }, everyMs);
    return () => {
      clearInterval(timer);
    };
  }, [everyMs]);
  return now;
}
