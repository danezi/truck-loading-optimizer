/** States of keys and deliveries as the screen names them (IN-01). */
import type { Tone } from "../../components/ui/tone";
import type { Delivery, StoredKey } from "./queries";

/** A key that ends within this many days is shown as ending soon. */
export const SOON_DAYS = 14;
const DAY_MS = 86_400_000;

/** State of an API key. `replaced`: rotated, still valid until its overlap ends. */
export type KeyState = "active" | "endingSoon" | "replaced" | "expired" | "revoked";

/**
 * What state a key is in at a moment.
 *
 * A rotated key keeps working until the end of its overlap: the API shortens its expiry and the
 * API refuses to rotate it again, so it is "replaced", neither revoked nor a key to rotate.
 *
 * @param key - The key.
 * @param now - The moment (ms since 1970).
 * @param replaced - Whether another key names this one in `rotated_from`.
 * @returns Its state.
 */
export function keyState(key: StoredKey, now: number, replaced = false): KeyState {
  // Only a revocation sets `revoked_at`, effective at once; comparing it with this device's clock
  // could show a revoked key as valid.
  if (key.revoked_at !== null) {
    return "revoked";
  }
  const ends = Date.parse(key.expires_at);
  // An unreadable expiry counts as passed: a key is never shown as valid on a guess.
  if (Number.isNaN(ends) || ends <= now) {
    return "expired";
  }
  if (replaced) {
    return "replaced";
  }
  return ends - now <= SOON_DAYS * DAY_MS ? "endingSoon" : "active";
}

/**
 * The keys that have a successor, by id: the API refuses to rotate them again.
 *
 * @param keys - The company's keys.
 * @returns Ids of the rotated keys.
 */
export function replacedKeys(keys: readonly StoredKey[]): ReadonlySet<string> {
  return new Set(keys.flatMap((key) => (key.rotated_from === null ? [] : [key.rotated_from])));
}

/**
 * Whether a key in this state can still be used and revoked.
 *
 * @param state - State of the key.
 * @returns `true` while it is valid.
 */
export function isUsable(state: KeyState): boolean {
  return state === "active" || state === "endingSoon" || state === "replaced";
}

/** Tone of a badge for each state of a key. */
export const KEY_TONES: Readonly<Record<KeyState, Tone | "neutral">> = {
  active: "success",
  endingSoon: "warning",
  replaced: "warning",
  expired: "neutral",
  revoked: "neutral",
};

/** State of a delivery: `queued` before its first attempt, `retrying` after a failed one. */
export type DeliveryState = "queued" | "retrying" | "delivered" | "dead";

/**
 * The state of a delivery; an unknown one counts as waiting, the only state that promises nothing.
 *
 * @param delivery - The delivery.
 * @returns Its state.
 */
export function deliveryState(delivery: Delivery): DeliveryState {
  if (delivery.status === "delivered" || delivery.status === "dead") {
    return delivery.status;
  }
  return delivery.attempts > 0 ? "retrying" : "queued";
}

/** Tone of a badge for each state of a delivery. */
export const DELIVERY_TONES: Readonly<Record<DeliveryState, Tone>> = {
  queued: "info",
  retrying: "warning",
  delivered: "success",
  dead: "danger",
};

/** Why an attempt failed, as the delivery worker records it (ADR-0053). */
export const DELIVERY_ERRORS = [
  "timeout",
  "tls_failed",
  "connection_failed",
  "address_refused",
  "request_invalid",
  "send_failed",
  "attempts_exhausted",
  "subscription_disabled",
] as const;

/** A failure the screen explains in words. */
export type DeliveryError = (typeof DELIVERY_ERRORS)[number];

/**
 * Whether the screen knows this failure; others are shown as the server wrote them.
 *
 * @param code - `last_error` of a delivery.
 * @returns Whether it is one of {@link DELIVERY_ERRORS}.
 */
export function isKnownError(code: string): code is DeliveryError {
  return (DELIVERY_ERRORS as readonly string[]).includes(code);
}
