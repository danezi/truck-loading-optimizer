import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { loadLevel } from "../../components/ui/load-gauge";
import { Skeleton } from "../../components/ui/skeleton";
import { Stat } from "../../components/ui/stat";
import { TONES, type Tone } from "../../components/ui/tone";
import { formatLoadShare, formatMass, formatShare } from "../../lib/units";
import { axleName } from "./axle-name";
import { axleShare, highestAxle, type PlanAnswer } from "./model";

// A figure beyond or close to its limit, in words: the top bar has no room for a gauge.
function LevelNote({ loadKg, limitKg }: { loadKg: number; limitKg: number | null }) {
  const { t } = useTranslation();
  const level = loadLevel(loadKg, limitKg);
  if (level === "ok") {
    return null;
  }
  const tone: Tone = level === "near" ? "warning" : "danger";
  const Icon = TONES[tone].icon;
  return (
    <span className={`flex items-center gap-1 text-xs font-medium ${TONES[tone].text}`}>
      <Icon aria-hidden="true" className="size-3.5 shrink-0" />
      {t(`level.${level}`)}
    </span>
  );
}

/**
 * How a movable bulkhead's mass counts (RE-01, TE-02, ADR-0071), for the inspector: counted in
 * the load, counted because its tare inclusion is unknown (with what to check), or part of the
 * tare (only a shift of the axle loads).
 *
 * @param bulkhead - The server's bulkhead figure.
 * @param t - Translation function.
 * @param mass - Formats a mass in kg.
 * @returns For example "80 kg, counted in the load".
 */
export function bulkheadText(
  bulkhead: PlanAnswer["figures"]["bulkheads"][number],
  t: TFunction,
  mass: (kg: number) => string,
): string {
  const key =
    bulkhead.in_tare === true
      ? "figures.bulkheadTare"
      : bulkhead.in_tare === false
        ? "figures.bulkheadCounted"
        : "figures.bulkheadUnsure";
  return t(key, { mass: mass(bulkhead.mass_kg) });
}

/**
 * The detail of the load figure: the payload, and the bulkheads counted in the load summed in
 * one short clause (the inspector lists each).
 *
 * @param figures - The plan's figures.
 * @param t - Translation function.
 * @param mass - Formats a mass in kg.
 * @param limit - The formatted payload.
 * @returns For example "of 10,000 kg · incl. 150 kg bulkheads · tare not known".
 */
function loadDetail(
  figures: PlanAnswer["figures"],
  t: TFunction,
  mass: (kg: number) => string,
  limit: string,
): string {
  const counted = figures.bulkheads.filter((b) => b.payload_kg > 0);
  const parts = [t("figures.of", { limit })];
  if (counted.length > 0) {
    const total = counted.reduce((sum, b) => sum + b.payload_kg, 0);
    parts.push(t("figures.withBulkheads", { count: counted.length, mass: mass(total) }));
  }
  if (counted.some((b) => b.in_tare === null)) {
    parts.push(t("figures.tareUnknown"));
  }
  return parts.join(" · ");
}

const ROW = "grid grid-cols-2 gap-x-8 gap-y-3 sm:flex sm:flex-wrap";

/**
 * Key figures of a plan for the top bar (CF-06, RE-02): space used, load, highest axle load and
 * pieces loaded. All of them come from the server.
 *
 * @param props - `figures` of the plan answer.
 * @returns The figures in a row.
 */
export function PlanFigures({ figures }: { figures: PlanAnswer["figures"] }) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  const axle = highestAxle(figures.axles);
  const share = axle === null ? null : axleShare(axle);
  const mass = (kg: number) => formatMass(Math.ceil(kg), units, language);
  const number = new Intl.NumberFormat(language);
  return (
    <div className={ROW}>
      <Stat
        compact
        label={t("figures.space")}
        value={formatShare(figures.volume_share, language)}
      />
      <Stat
        compact
        label={t("figures.load")}
        value={mass(figures.payload_used_kg)}
        detail={loadDetail(figures, t, mass, formatMass(figures.payload_kg, units, language))}
        status={<LevelNote loadKg={figures.payload_used_kg} limitKg={figures.payload_kg} />}
      />
      <Stat
        compact
        label={t("figures.axle")}
        value={
          axle === null
            ? "–"
            : share === null
              ? t("figures.unknown")
              : formatLoadShare(share, language)
        }
        detail={
          axle === null
            ? t(figures.units_loaded === 0 ? "figures.nothing" : "figures.noAxles")
            : t("figures.fullLoad", { axle: axleName(axle, t, language) })
        }
        status={axle !== null && <LevelNote loadKg={axle.load_kg} limitKg={axle.limit_kg} />}
      />
      <Stat
        compact
        label={t("figures.units")}
        value={number.format(figures.units_loaded)}
        detail={t("figures.of", { limit: number.format(figures.units_total) })}
      />
    </div>
  );
}

/**
 * Placeholder of {@link PlanFigures} while the plan is loading.
 *
 * @returns Four grey figures.
 */
export function PlanFiguresSkeleton() {
  return (
    <div className={ROW}>
      {["w-20", "w-36", "w-28", "w-20"].map((width, index) => (
        <div key={index} className="space-y-1.5">
          <Skeleton className="h-3 w-16" />
          <Skeleton className={`h-5 ${width}`} />
        </div>
      ))}
    </div>
  );
}
