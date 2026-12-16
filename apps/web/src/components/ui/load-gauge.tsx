import { useId } from "react";

import { cn } from "../../lib/utils";
import { TONES, type Tone } from "./tone";

/** The gauge ends at this share of the limit, so that an overload is drawn past the limit mark. */
const SCALE_END = 1.25;

/** From this share of the limit the load counts as near the limit. */
const NEAR_LIMIT = 0.95;

/** How a load stands to its limit. */
export type LoadLevel = "ok" | "near" | "over" | "unknown";

const LEVEL_TONE: Readonly<Record<LoadLevel, Tone | null>> = {
  ok: null,
  near: "warning",
  over: "danger",
  unknown: "danger",
};

/**
 * Compare a load with its limit.
 *
 * @param share - Load over limit (1 = at the limit), or `null` when the limit is unknown.
 * @returns `over` above the limit, `near` from 95 %, `unknown` without a limit, else `ok`.
 */
export function loadLevel(share: number | null): LoadLevel {
  if (share === null) {
    return "unknown";
  }
  // One millionth covers rounding only, as in the validator.
  if (share > 1 + 1e-6) {
    return "over";
  }
  return share >= NEAR_LIMIT ? "near" : "ok";
}

/** Props of {@link LoadGauge}. */
export interface LoadGaugeProps {
  /** What carries the load, e.g. "Front axle". */
  label: string;
  /** Load over limit (1 = at the limit), or `null` when the limit is unknown. */
  share: number | null;
  /** The share as text, e.g. "81 %". */
  valueText: string;
  /** Load and limit as text, e.g. "5,763 of 7,100 kg". */
  detail: string;
  /** Says in words how the load stands to its limit; shown unless the level is `ok`. */
  levelText: Readonly<Record<LoadLevel, string>>;
}

/**
 * A payload or axle load against its limit. The scale goes on past the limit mark, so an
 * overload never looks like a full but legal load (the reason it is not a progress bar).
 *
 * @param props - Label, share and texts.
 * @returns The gauge.
 */
export function LoadGauge({ label, share, valueText, detail, levelText }: LoadGaugeProps) {
  const id = useId();
  const level = loadLevel(share);
  const tone = LEVEL_TONE[level];
  const Icon = tone === null ? null : TONES[tone].icon;
  const position = share === null ? 0 : Math.min(Math.max(share, 0), SCALE_END) / SCALE_END;
  const fill = { ok: "bg-foreground", near: "bg-warning", over: "bg-danger", unknown: "" }[level];
  return (
    <div className="space-y-1.5 text-sm">
      <div className="flex items-baseline justify-between gap-3">
        <span id={id}>{label}</span>
        <span className="font-semibold">{valueText}</span>
      </div>
      <div
        role="meter"
        aria-labelledby={id}
        aria-valuemin={0}
        aria-valuemax={SCALE_END * 100}
        aria-valuenow={Math.round(position * SCALE_END * 100)}
        aria-valuetext={`${valueText}, ${detail}, ${levelText[level]}`}
        className="data-colour relative h-2"
      >
        <div className="absolute inset-0 overflow-hidden rounded-full bg-muted outline outline-input">
          <div className={cn("h-full", fill)} style={{ width: `${String(position * 100)}%` }} />
        </div>
        {/* The limit: a mark taller than the bar. */}
        <div
          className="absolute -inset-y-1 w-0.5 rounded-full bg-foreground outline outline-surface"
          style={{ left: `${String(100 / SCALE_END)}%` }}
        />
      </div>
      <p className="text-muted-foreground">{detail}</p>
      {tone !== null && Icon !== null && (
        <p className={cn("flex items-center gap-1.5 font-medium", TONES[tone].text)}>
          <Icon aria-hidden="true" className="size-4 shrink-0" />
          {levelText[level]}
        </p>
      )}
    </div>
  );
}
