/**
 * Zod for this app; everything imports it from here.
 *
 * By default Zod tries to compile schemas with `new Function`. The content security policy forbids
 * that, rightly, and the browser would report every attempt as a violation.
 */
// eslint-disable-next-line no-restricted-imports -- the one place that sets it up
import { z } from "zod";

z.config({ jitless: true });

export { z };
