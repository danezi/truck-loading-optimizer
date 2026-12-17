import { useEffect, useMemo } from "react";

/**
 * Something that holds memory on the graphics card (geometry, material, texture): made once and
 * freed when it is replaced or no longer shown.
 *
 * @param create - Makes it.
 * @param deps - Everything `create` uses; another value makes a new one.
 * @returns The thing.
 */
export function useDisposable<T extends { dispose: () => void }>(
  create: () => T,
  deps: readonly unknown[],
): T {
  // eslint-disable-next-line react-hooks/exhaustive-deps, react-hooks/use-memo -- the caller's list
  const value = useMemo(create, deps);
  useEffect(
    () => () => {
      value.dispose();
    },
    [value],
  );
  return value;
}
