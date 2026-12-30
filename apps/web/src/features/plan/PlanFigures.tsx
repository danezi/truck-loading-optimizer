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
 * How a movable bulkhead's mass counts in the load (RE-01, TE-02, ADR-0071): included in the
 * payload, included because its tare inclusion is unknown, or in the tare (only a shift).
 *
 * @param bulkhead - The server's bulkhead figure.
 * @param t - Translation function.
 * @param mass - Formats a mass in kg.
 * @returns For example "bulkhead B1 80 kg included".
 */
export function bulkheadLine(
  bulkhead: PlanAnswer["figures"]["bulkheads"][number],
  t: TFunction,
  mass: (kg: number) => string,
): string {
  const values = { label: bulkhead.label, mass: mass(bulkhead.mass_kg) };
  if (bulkhead.in_tare === true) {
    return t("figures.bulkheadTare", values);
  }
  return t(
    bulkhead.in_tare === false ? "figures.bulkheadIncluded" : "figures.bulkheadUnsure",
    values,
  );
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
        detail={[
          t("figures.of", { limit: formatMass(figures.payload_kg, units, language) }),
          ...figures.bulkheads.map((bulkhead) => bulkheadLine(bulkhead, t, mass)),
        ].join(" · ")}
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
