import { cn } from "../../lib/utils";

const STOP_COLOURS = [
  "bg-stop-1",
  "bg-stop-2",
  "bg-stop-3",
  "bg-stop-4",
  "bg-stop-5",
  "bg-stop-6",
] as const;

const STOP_FILLS = [
  "fill-stop-1",
  "fill-stop-2",
  "fill-stop-3",
  "fill-stop-4",
  "fill-stop-5",
  "fill-stop-6",
] as const;

/**
 * The fill colour of a stop in drawings. The colours repeat after six stops, so always write the
 * stop's number next to it.
 *
 * @param number - Number of the stop, from 1, or `null` for goods without a stop.
 * @returns A Tailwind class.
 */
export function stopFill(number: number | null): string {
  return number === null
    ? "fill-stop-none"
    : (STOP_FILLS[(number - 1) % STOP_FILLS.length] ?? "fill-stop-none");
}

/**
 * The number of a delivery stop on its colour. Colour never stands alone: the number says which
 * stop it is.
 *
 * @param props - `number` of the stop, from 1.
 * @returns The mark; hidden from screen readers, so put the stop's name beside it.
 */
export function StopMark({ number }: { number: number }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "data-colour grid h-6 min-w-6 shrink-0 place-items-center rounded-sm px-1 text-sm font-semibold text-stop-foreground",
        STOP_COLOURS[(number - 1) % STOP_COLOURS.length],
      )}
    >
      {number}
    </span>
  );
}
