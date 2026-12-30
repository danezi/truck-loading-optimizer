import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { useElementSize } from "../../app/media";
import { stopFill } from "../../components/ui/stop-mark";
import { formatSize } from "../../lib/units";
import { cn } from "../../lib/utils";
import type { Marks } from "./control";
import type { PlacedBox, Vector } from "./model";
import type { StandingBulkhead } from "./scene/vehicle-parts";

// Smallest size of a stop number on the screen.
const MIN_FONT_PX = 11;

/** Props of {@link FlatView}. */
export interface FlatViewProps {
  /** Name of the vehicle. */
  vehicle: string;
  /** Length, width and height of the cargo space (cm). */
  interior: Vector;
  /** The placed units. */
  boxes: readonly PlacedBox[];
  /** Outlined and faded units (CF-02, CF-03). */
  marks: Pick<Marks, "chosen" | "dimmed">;
  /** Movable bulkheads standing in the cargo space (TE-02); none by default. */
  bulkheads?: readonly StandingBulkhead[];
}

/**
 * The load drawn to scale from the side and from above, with the front wall on the left. It needs
 * no 3D graphics, so it also serves devices without them.
 *
 * @param props - Cargo space, units and selection.
 * @returns Both drawings.
 */
export function FlatView({ vehicle, interior, boxes, marks, bulkheads = [] }: FlatViewProps) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  const [length, width, height] = interior;
  // Both drawings get the width at which the taller one still fits: one scale, aligned doors.
  const ratio = length / Math.max(width, height);
  return (
    <div
      className="mx-auto flex w-full flex-col gap-6"
      style={{ maxWidth: `min(56rem, calc(36cqh * ${String(ratio)}))` }}
    >
      <Drawing view="side" {...{ vehicle, interior, boxes, marks, bulkheads }} />
      <Drawing view="top" {...{ vehicle, interior, boxes, marks, bulkheads }} />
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
  marks,
  bulkheads = [],
}: FlatViewProps & { view: "side" | "top" }) {
  const { t } = useTranslation();
  const [ref, size] = useElementSize();
  const [length, width, height] = interior;
  // Seen from the left wall, or from above with the left wall at the bottom: both drawings have
  // the same left and right. The axis drawn upwards, and the axis the eye looks along.
  const [up, depth] = view === "side" ? ([2, 1] as const) : ([1, 2] as const);
  const top = view === "side" ? height : width;
  // Farther units first, so that nearer ones cover them.
  const far = (box: PlacedBox) =>
    view === "side" ? box.origin[depth] : -(box.origin[depth] + box.size[depth]);
  const sorted = [...boxes].sort((a, b) => far(b) - far(a));
  const flat = (box: PlacedBox) => ({
    x: box.origin[0],
    y: top - box.origin[up] - box.size[up],
    w: box.size[0],
    h: box.size[up],
  });
  // Pixels per centimetre as drawn: the numbers stay readable on a small screen too.
  const scale = size === null ? null : Math.min(size.width / length, size.height / top);
  const font = Math.max(length / 42, scale ? MIN_FONT_PX / scale : 0);
  const line = length / 500;
  return (
    <figure>
      <figcaption className="mb-1.5 flex justify-between text-sm text-foreground">
        <span>{t("view.front")}</span>
        <span className="font-semibold">{t(`view.${view}`)}</span>
        <span>{t("view.doors")}</span>
      </figcaption>
      <svg
        ref={ref}
        role="img"
        aria-label={t("view.description", {
          view: t(`view.${view}`),
          vehicle,
          units: boxes.length,
        })}
        viewBox={`${String(-line)} ${String(-line)} ${String(length + 2 * line)} ${String(top + 2 * line)}`}
        className="data-colour block w-full"
      >
        <rect width={length} height={top} className="fill-surface" />
        {sorted.map((box) => {
          const { x, y, w, h } = flat(box);
          const faded = marks.dimmed?.has(box.id) === true;
          return (
            <g key={box.id}>
              <rect
                x={x}
                y={y}
                width={w}
                height={h}
                strokeWidth={line}
                className={cn(stopFill(box.stop), "stroke-surface")}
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
              {/* A veil, not transparency: units behind must not shine through. */}
              {faded && <rect x={x} y={y} width={w} height={h} className="fill-surface/65" />}
            </g>
          );
        })}
        {/* A bulkhead is a wall across the whole space, from the floor to the roof (ADR-0062):
            drawn at its true place and widened evenly on a long body only so that it shows, with
            its name above it in the side view. Before the outlines, which stay on top. */}
        {bulkheads.map((bulkhead) => {
          const w = Math.max(bulkhead.thicknessCm, line * 3);
          const centre = bulkhead.xCm + bulkhead.thicknessCm / 2;
          return (
            <g key={bulkhead.label}>
              <title>{t("view.bulkhead", { label: bulkhead.label })}</title>
              <rect x={centre - w / 2} width={w} height={top} className="fill-scene-bulkhead" />
              {view === "side" && (
                <text
                  x={centre}
                  y={font}
                  fontSize={font}
                  textAnchor="middle"
                  dominantBaseline="central"
                  paintOrder="stroke"
                  strokeWidth={line * 2}
                  className="fill-foreground stroke-surface font-semibold"
                >
                  {bulkhead.label}
                </text>
              )}
            </g>
          );
        })}
        {/* Outlines on top: a selected unit may be hidden behind others. */}
        {boxes
          .filter((box) => marks.chosen.has(box.id))
          .map((box) => {
            const { x, y, w, h } = flat(box);
            return (
              <rect
                key={box.id}
                x={x}
                y={y}
                width={w}
                height={h}
                strokeWidth={line * 2.5}
                className="fill-none stroke-foreground"
              />
            );
          })}
        {/* The walls last, so that no unit's edge covers them. */}
        <rect width={length} height={top} strokeWidth={line} className="fill-none stroke-input" />
      </svg>
    </figure>
  );
}
