import { useId } from "react";

import { cn } from "../../lib/utils";
import { TONES, type Tone } from "./tone";

/** The gauge ends at this share of the limit, so that an overload is drawn past the limit mark. */
const SCALE_END = 1.25;

/** From this share of the limit the load counts as near the limit. */
const NEAR_LIMIT = 0.95;

/** Covers rounding only; the validator allows the same (kg). */
const TOLERANCE_KG = 1e-6;

/** How a load stands to its limit. */
export type LoadLevel = "ok" | "near" | "over" | "lifted" | "unknown";

const LEVEL_TONE: Readonly<Record<LoadLevel, Tone | null>> = {
  ok: null,
  near: "warning",
  over: "danger",
  lifted: "danger",
  unknown: "danger",
};

/**
 * Compare a load with its limit, as the validator does.
 *
 * @param loadKg - The highest load (kg); below zero when the axle lifts off.
 * @param limitKg - Its limit (kg), or `null` when unknown.
 * @param lowestKg - The lowest load over the mass ranges (kg), when known: lift-off is judged on
 *   it, as the validator does.
 * @returns `lifted` below zero, `unknown` without a limit, `over` above it, `near` from 95 %, else
 *   `ok`.
 */
export function loadLevel(loadKg: number, limitKg: number | null, lowestKg = loadKg): LoadLevel {
  if (Math.min(loadKg, lowestKg) < -TOLERANCE_KG) {
    return "lifted";
  }
  if (limitKg === null) {
    return "unknown";
  }
  if (loadKg > limitKg + TOLERANCE_KG) {
    return "over";
  }
  return loadKg >= NEAR_LIMIT * limitKg ? "near" : "ok";
}

/** Props of {@link LoadGauge}. */
export interface LoadGaugeProps {
  /** What carries the load, e.g. "Front axle". */
  label: string;
  /** The load (kg); below zero when the axle lifts off. */
  loadKg: number;
  /** Its limit (kg), or `null` when unknown. */
  limitKg: number | null;
  /** The share as text, e.g. "81 %". */
  valueText: string;
  /** Load and limit as text, e.g. "5,763 of 7,100 kg". */
  detail: string;
  /** Says in words how the load stands to its limit; shown unless the level is `ok`. */
  levelText: Readonly<Record<LoadLevel, string>>;
  /** The lowest load (kg), for lift-off; the load itself when not given. */
  lowestKg?: number;
  /** Only label, value and bar: the detail stays in the meter's text for screen readers. */
  compact?: boolean;
}

/**
 * A payload or axle load against its limit. The scale goes on past the limit mark, so an
 * overload never looks like a full but legal load (the reason it is not a progress bar).
 *
 * @param props - Label, load, limit and texts.
 * @returns The gauge.
 */
export function LoadGauge(props: LoadGaugeProps) {
  const { label, loadKg, limitKg, valueText, detail, levelText, lowestKg, compact = false } = props;
  const id = useId();
  const level = loadLevel(loadKg, limitKg, lowestKg);
  const tone = LEVEL_TONE[level];
  const Icon = tone === null ? null : TONES[tone].icon;
  const share = limitKg ? loadKg / limitKg : 0;
  const position = Math.min(Math.max(share, 0), SCALE_END) / SCALE_END;
  const fill = {
    ok: "bg-foreground",
    near: "bg-warning",
    over: "bg-danger",
    lifted: "",
    unknown: "",
  }[level];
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
      {!compact && <p className="text-muted-foreground">{detail}</p>}
      {tone !== null && Icon !== null && (
        <p className={cn("flex items-center gap-1.5 font-medium", TONES[tone].text)}>
          <Icon aria-hidden="true" className="size-4 shrink-0" />
          {levelText[level]}
        </p>
      )}
    </div>
  );
}
