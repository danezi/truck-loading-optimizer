/**
 * Verify a TLO webhook request in TypeScript, with `node:crypto` only.
 *
 * Use it in your receiver before trusting a request (docs/integration/webhooks.md): read the
 * raw body as bytes before any JSON parsing, call {@link verify} with the webhook's secret
 * (`whsec_...`), the `TLO-Signature` header and that body; refuse the request (400) when it
 * returns false, otherwise answer 2xx quickly and ignore an event whose `TLO-Event-Id` you
 * already handled.
 *
 * Run as a script (`node verify-webhook.ts`), it reads `{"secret", "header", "body", "now"}`
 * as JSON from standard input and prints `{"valid": true|false}`. The project runs it against
 * real deliveries in CI.
 */

import { createHmac, timingSafeEqual } from "node:crypto";
import { readFileSync } from "node:fs";

/** Largest accepted distance between the signature time and this clock (s). */
export const TOLERANCE_S = 300;

/**
 * True if `header` signs `body` with `secret` and is recent enough.
 *
 * @param secret - The webhook's secret, `whsec_...`.
 * @param header - The `TLO-Signature` header: `t=<unix seconds>,v1=<hex>`.
 * @param body - The raw request body.
 * @param nowS - The current Unix time in seconds (default: this clock).
 * @param toleranceS - Largest accepted age or advance of `t` (s), against replays.
 */
export function verify(
  secret: string,
  header: string,
  body: Buffer,
  nowS: number = Date.now() / 1000,
  toleranceS: number = TOLERANCE_S,
): boolean {
  let stamp: number | undefined;
  const signatures: string[] = [];
  for (const part of header.split(",")) {
    const [name, ...rest] = part.trim().split("=");
    const value = rest.join("=");
    if (name === "t" && /^[0-9]{1,12}$/.test(value) && stamp === undefined) stamp = Number(value);
    else if (name === "v1" && /^[0-9a-f]{64}$/.test(value)) signatures.push(value);
  }
  if (stamp === undefined || signatures.length === 0) return false;
  if (Math.abs(nowS - stamp) > toleranceS) return false;
  const expected = createHmac("sha256", secret)
    .update(Buffer.concat([Buffer.from(`${stamp}.`), body]))
    .digest();
  return signatures.some((s) => timingSafeEqual(Buffer.from(s, "hex"), expected));
}

/** Read a request as JSON from standard input and print whether it verifies. */
function main(): void {
  const request = JSON.parse(readFileSync(0, "utf-8")) as {
    secret: string;
    header: string;
    body: string;
    now?: number;
  };
  const valid = verify(request.secret, request.header, Buffer.from(request.body), request.now);
  console.log(JSON.stringify({ valid }));
}

// Run only as a script, not when imported (Node.js 24.2+).
if (import.meta.main) {
  main();
}
