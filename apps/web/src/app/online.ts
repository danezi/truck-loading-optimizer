import { useSyncExternalStore } from "react";

function subscribe(onChange: () => void): () => void {
  window.addEventListener("online", onChange);
  window.addEventListener("offline", onChange);
  return () => {
    window.removeEventListener("online", onChange);
    window.removeEventListener("offline", onChange);
  };
}

/**
 * Whether the device has a network (NF-04).
 *
 * The browser's own judgement: `false` means certainly offline; `true` only that a network is
 * there, not that the server answers (the server status in the top bar says that).
 *
 * @returns `true` while the device has a network.
 */
export function useOnline(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => navigator.onLine,
    () => true,
  );
}
