/** States of keys and deliveries as the screen names them (IN-01). */
import type { Tone } from "../../components/ui/tone";
import type { Delivery, StoredKey } from "./queries";

/** A key that ends within this many days is shown as ending soon. */
export const SOON_DAYS = 14;
const DAY_MS = 86_400_000;

/** State of an API key. */
export type KeyState = "active" | "endingSoon" | "expired" | "revoked";

/**
 * What state a key is in at a moment.
 *
 * A rotated key keeps working until the end of its overlap: the API shortens its expiry, so it is
 * "ending soon", not revoked.
 *
 * @param key - The key.
 * @param now - The moment (ms since 1970).
 * @returns Its state.
 */
export function keyState(key: StoredKey, now: number): KeyState {
  // Only a revocation sets `revoked_at`, effective at once; comparing it with this device's clock
  // could show a revoked key as valid.
  if (key.revoked_at !== null) {
    return "revoked";
  }
  const ends = Date.parse(key.expires_at);
  if (ends <= now) {
    return "expired";
  }
  return ends - now <= SOON_DAYS * DAY_MS ? "endingSoon" : "active";
}

/**
 * Whether a key in this state can still be used, rotated and revoked.
 *
 * @param state - State of the key.
 * @returns `true` while it is valid.
 */
export function isUsable(state: KeyState): boolean {
  return state === "active" || state === "endingSoon";
}

/** Tone of a badge for each state of a key. */
export const KEY_TONES: Readonly<Record<KeyState, Tone | "neutral">> = {
  active: "success",
  endingSoon: "warning",
  expired: "neutral",
  revoked: "neutral",
};

/** State of a delivery, as the API names it. */
export type DeliveryState = "pending" | "delivered" | "dead";

/**
 * The state of a delivery; an unknown one counts as pending, the only state that promises nothing.
 *
 * @param delivery - The delivery.
 * @returns Its state.
 */
export function deliveryState(delivery: Delivery): DeliveryState {
  return delivery.status === "delivered" || delivery.status === "dead"
    ? delivery.status
    : "pending";
}

/** Tone of a badge for each state of a delivery. */
export const DELIVERY_TONES: Readonly<Record<DeliveryState, Tone>> = {
  pending: "info",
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
