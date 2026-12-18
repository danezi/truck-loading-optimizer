import type { TFunction } from "i18next";
import { ChevronDown } from "lucide-react";
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { Button } from "../../components/ui/button";
import { StopMark } from "../../components/ui/stop-mark";
import { formatShare } from "../../lib/units";
import { cn } from "../../lib/utils";
import {
  CAPACITY_STEPS,
  type CAPACITY_BANDS,
  type ColourClass,
  type ColourMode,
  type FRAGILITY_CLASSES,
  type GOODS_TYPES,
} from "./colour-modes";
import type { SceneToken } from "./scene/palette";

// Whole class names, so that Tailwind finds them.
const SWATCH: Partial<Record<SceneToken, string>> = {
  "stop-none": "bg-stop-none",
  "heat-1": "bg-heat-1",
  "heat-2": "bg-heat-2",
  "heat-3": "bg-heat-3",
  "heat-4": "bg-heat-4",
  "type-1": "bg-type-1",
  "type-2": "bg-type-2",
  "type-3": "bg-type-3",
  "type-4": "bg-type-4",
  "type-5": "bg-type-5",
  "type-6": "bg-type-6",
};

/** Props of {@link ColourLegend}. */
export interface ColourLegendProps {
  /** The colour mode on screen; not `packaging`. */
  mode: Exclude<ColourMode, "packaging">;
  /** Its classes, in order. */
  classes: readonly ColourClass[];
  /** Extra classes for the box, e.g. its place over the picture. */
  className?: string;
}

/**
 * What the colours of the goods mean (SI-04): every class with its colour, its icon (or the stop
 * number) and its name, so that colour never carries the meaning alone. The counts are the units
 * on board. It folds away to free the picture.
 *
 * @param props - Mode and classes.
 * @returns The legend.
 */
export function ColourLegend({ mode, classes, className }: ColourLegendProps) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const titleId = useId();
  const listId = useId();
  const [open, setOpen] = useState(true);
  return (
    <section
      aria-labelledby={titleId}
      className={cn(
        "rounded-lg bg-surface py-1 pr-1 pl-3 text-sm text-surface-foreground shadow-panel",
        className,
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <h3 id={titleId} className="font-semibold">
          {t(`colours.legend.${mode}`)}
        </h3>
        <Button
          variant="ghost"
          size="icon"
          aria-expanded={open}
          aria-controls={listId}
          aria-label={t(open ? "colours.hide" : "colours.show")}
          onClick={() => {
            setOpen(!open);
          }}
        >
          <ChevronDown
            aria-hidden="true"
            className={cn(
              "transition-transform duration-[var(--duration-fast)]",
              !open && "-rotate-90",
            )}
          />
        </Button>
      </div>
      <div id={listId} hidden={!open} className="pr-2 pb-2">
        {mode === "capacity" && (
          <p className="text-xs text-muted-foreground">{t("colours.capacityNote")}</p>
        )}
        <ul className="mt-2 grid gap-1.5">
          {classes.map((entry) => {
            const Icon = entry.icon;
            return (
              <li
                key={entry.key}
                className={cn(
                  "flex items-center gap-2",
                  entry.units === 0 && "text-muted-foreground",
                )}
              >
                {entry.stop === undefined ? (
                  <>
                    <span
                      aria-hidden="true"
                      className={cn(
                        "data-colour size-4 shrink-0 rounded-sm outline outline-input",
                        SWATCH[entry.token],
                      )}
                    />
                    <Icon aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
                  </>
                ) : (
                  <StopMark number={entry.stop} />
                )}
                <span className="min-w-0 flex-1 break-words">
                  {nameOf(mode, entry, t, language)}
                </span>
                <span className="text-muted-foreground tabular-nums">
                  {t(entry.units === 1 ? "colours.unitsOne" : "colours.unitsMany", {
                    count: entry.units,
                  })}
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}

function capacityBounds(key: string): [number, number] {
  const [light, medium] = CAPACITY_STEPS;
  switch (key) {
    case "light":
      return [0, light];
    case "medium":
      return [light, medium];
    default:
      return [medium, 1];
  }
}

function nameOf(
  mode: ColourLegendProps["mode"],
  entry: ColourClass,
  t: TFunction,
  language: string,
): string {
  // The keys come from the lists of colour-modes.ts; each has a text in every language.
  switch (mode) {
    case "stop":
      if (entry.stop === undefined) {
        return t("colours.stop.none");
      }
      return entry.stopName ?? t("colours.stop.number", { number: entry.stop });
    case "fragility":
      return entry.key === "unknown"
        ? t("colours.fragilityUnknown")
        : t(`fragility.${entry.key as (typeof FRAGILITY_CLASSES)[number]}`);
    case "type":
      return t(`colours.type.${entry.key as (typeof GOODS_TYPES)[number]}`);
    case "capacity": {
      const [low, high] = capacityBounds(entry.key);
      return t(`colours.capacity.${entry.key as (typeof CAPACITY_BANDS)[number]}`, {
        low: formatShare(low, language),
        high: formatShare(high, language),
      });
    }
  }
}
