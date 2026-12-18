import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";

import { StopMark } from "../../components/ui/stop-mark";
import { cn } from "../../lib/utils";
import type {
  CAPACITY_BANDS,
  ColourClass,
  ColourMode,
  FRAGILITY_CLASSES,
  GOODS_TYPES,
} from "./colour-modes";
import type { SceneToken } from "./scene/palette";

// Whole class names, so that Tailwind finds them.
const SWATCH: Partial<Record<SceneToken, string>> = {
  "stop-1": "bg-stop-1",
  "stop-2": "bg-stop-2",
  "stop-3": "bg-stop-3",
  "stop-4": "bg-stop-4",
  "stop-5": "bg-stop-5",
  "stop-6": "bg-stop-6",
  "stop-none": "bg-stop-none",
  "heat-1": "bg-heat-1",
  "heat-2": "bg-heat-2",
  "heat-3": "bg-heat-3",
  "heat-4": "bg-heat-4",
};

/** Props of {@link ColourLegend}. */
export interface ColourLegendProps {
  /** The colour mode on screen; not `packaging`. */
  mode: Exclude<ColourMode, "packaging">;
  /** Its classes that occur in the plan. */
  classes: readonly ColourClass[];
  /** Extra classes for the box, e.g. its place over the picture. */
  className?: string;
}

/**
 * What the colours of the goods mean (SI-04): every class with its colour, its icon and its name,
 * so that colour never carries the meaning alone.
 *
 * @param props - Mode and classes.
 * @returns The legend.
 */
export function ColourLegend({ mode, classes, className }: ColourLegendProps) {
  const { t } = useTranslation();
  return (
    <section
      aria-labelledby="colour-legend-title"
      className={cn(
        "rounded-lg bg-surface p-3 text-sm text-surface-foreground shadow-panel",
        className,
      )}
    >
      <h3 id="colour-legend-title" className="font-semibold">
        {t(`colours.modes.${mode}`)}
      </h3>
      {mode === "capacity" && (
        <p className="mt-1 text-xs text-muted-foreground">{t("colours.capacityNote")}</p>
      )}
      <ul className="mt-2 grid gap-1.5">
        {classes.map((entry) => {
          const Icon = entry.icon;
          return (
            <li key={entry.key} className="flex items-center gap-2">
              <span
                aria-hidden="true"
                className={cn(
                  "data-colour size-4 shrink-0 rounded-sm outline outline-input",
                  SWATCH[entry.token],
                )}
              />
              {entry.stop === undefined ? (
                <Icon aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
              ) : (
                <StopMark number={entry.stop} />
              )}
              <span className="min-w-0 flex-1 break-words">{nameOf(mode, entry, t)}</span>
              <span className="text-muted-foreground tabular-nums">
                {t(entry.units === 1 ? "colours.unitsOne" : "colours.unitsMany", {
                  count: entry.units,
                })}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function nameOf(mode: ColourLegendProps["mode"], entry: ColourClass, t: TFunction): string {
  if (mode === "stop") {
    if (entry.stop === undefined) {
      return t("colours.stop.none");
    }
    return entry.stopName ?? t("colours.stop.number", { number: entry.stop });
  }
  // The keys come from the lists of colour-modes.ts; each has a text in every language.
  switch (mode) {
    case "fragility":
      return t(`fragility.${entry.key as (typeof FRAGILITY_CLASSES)[number]}`);
    case "type":
      return t(`colours.type.${entry.key as (typeof GOODS_TYPES)[number]}`);
    case "capacity":
      return t(`colours.capacity.${entry.key as (typeof CAPACITY_BANDS)[number]}`);
  }
}
