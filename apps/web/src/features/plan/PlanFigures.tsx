import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { loadLevel } from "../../components/ui/load-gauge";
import { Skeleton } from "../../components/ui/skeleton";
import { Stat } from "../../components/ui/stat";
import { TONES, type Tone } from "../../components/ui/tone";
import { formatLoadShare, formatMass, formatShare } from "../../lib/units";
import { capitalised } from "../../lib/utils";
import { highestAxle, type PlanAnswer } from "./model";

// A figure beyond or close to its limit, in words: the top bar has no room for a gauge.
function LevelNote({ share }: { share: number | null }) {
  const { t } = useTranslation();
  const level = loadLevel(share);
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
        value={mass(figures.mass_kg)}
        detail={t("figures.of", { limit: formatMass(figures.payload_kg, units, language) })}
        status={<LevelNote share={figures.mass_kg / figures.payload_kg} />}
      />
      <Stat
        compact
        label={t("figures.axle")}
        value={
          axle === null
            ? "–"
            : axle.share === null
              ? t("figures.unknown")
              : formatLoadShare(axle.share, language)
        }
        detail={axle === null ? t("figures.noAxles") : capitalised(axle.label, language)}
        status={axle !== null && <LevelNote share={axle.share} />}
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
