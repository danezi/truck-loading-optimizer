import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { stopFill } from "../../components/ui/stop-mark";
import { formatSize } from "../../lib/units";
import { cn } from "../../lib/utils";
import type { PlacedBox, Vector } from "./model";

/** Props of {@link FlatView}. */
export interface FlatViewProps {
  /** Name of the vehicle. */
  vehicle: string;
  /** Length, width and height of the cargo space (cm). */
  interior: Vector;
  /** The placed units. */
  boxes: readonly PlacedBox[];
  /** Line whose units are highlighted, or `null`. */
  selected: string | null;
}

/**
 * The load drawn to scale from the side and from above, with the front wall on the left. It needs
 * no 3D graphics, so it also serves devices without them.
 *
 * @param props - Cargo space, units and selection.
 * @returns Both drawings.
 */
export function FlatView({ vehicle, interior, boxes, selected }: FlatViewProps) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-6">
      <Drawing view="side" {...{ vehicle, interior, boxes, selected }} />
      <Drawing view="top" {...{ vehicle, interior, boxes, selected }} />
      <p className="text-center text-sm text-foreground">
        {vehicle}. {t("view.interior", { size: formatSize(interior, units, language) })}
      </p>
    </div>
  );
}

function Drawing({
  view,
  vehicle,
  interior,
  boxes,
  selected,
}: FlatViewProps & { view: "side" | "top" }) {
  const { t } = useTranslation();
  const [length, width, height] = interior;
  // Seen from the left wall, or from above with the left wall at the bottom: both drawings have
  // the same left and right. The axis drawn upwards, and the axis the eye looks along.
  const [up, depth] = view === "side" ? ([2, 1] as const) : ([1, 2] as const);
  const top = view === "side" ? height : width;
  // Farther units first, so that nearer ones cover them.
  const far = (box: PlacedBox) =>
    view === "side" ? box.origin[depth] : -(box.origin[depth] + box.size[depth]);
  const sorted = [...boxes].sort((a, b) => far(b) - far(a));
  const font = length / 42;
  const line = length / 500;
  return (
    <figure>
      <figcaption className="mb-1.5 flex justify-between text-sm text-foreground">
        <span>{t("view.front")}</span>
        <span className="font-semibold">{t(`view.${view}`)}</span>
        <span>{t("view.doors")}</span>
      </figcaption>
      <svg
        role="img"
        aria-label={t("view.description", {
          view: t(`view.${view}`),
          vehicle,
          units: boxes.length,
        })}
        viewBox={`${String(-line)} ${String(-line)} ${String(length + 2 * line)} ${String(top + 2 * line)}`}
        className="data-colour block max-h-[30dvh] w-full"
      >
        <rect width={length} height={top} className="fill-surface" />
        {sorted.map((box) => {
          const [w, h] = [box.size[0], box.size[up]];
          const [x, y] = [box.origin[0], top - box.origin[up] - h];
          const on = selected === box.lineId;
          return (
            <g key={box.id} className={cn(selected !== null && !on && "opacity-35")}>
              <rect
                x={x}
                y={y}
                width={w}
                height={h}
                strokeWidth={on ? line * 2.5 : line}
                className={cn(stopFill(box.stop), on ? "stroke-foreground" : "stroke-surface")}
              />
              {box.stop !== null && Math.min(w, h) > font * 1.2 && (
                <text
                  x={x + w / 2}
                  y={y + h / 2}
                  fontSize={font}
                  textAnchor="middle"
                  dominantBaseline="central"
                  className="fill-stop-foreground font-semibold"
                >
                  {box.stop}
                </text>
              )}
            </g>
          );
        })}
        {/* The walls last, so that no unit's edge covers them. */}
        <rect width={length} height={top} strokeWidth={line} className="fill-none stroke-input" />
      </svg>
    </figure>
  );
}
