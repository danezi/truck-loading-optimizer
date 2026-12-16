import { useRef, type KeyboardEvent, type PointerEvent } from "react";

import { cn } from "../../lib/utils";

/** Width change of one arrow key press (px). */
const STEP_PX = 16;

/** Props of {@link ResizeHandle}. */
export interface ResizeHandleProps {
  /** Name for screen readers, e.g. "Width of the load panel". */
  label: string;
  /** Id of the panel it resizes. */
  controls: string;
  /** Current width of the panel (px). */
  width: number;
  /** Smallest width (px). */
  min: number;
  /** Largest width (px). */
  max: number;
  /** The side of the screen the panel is on: dragging away from that side makes it wider. */
  side: "left" | "right";
  /** Called with the new width, already within the limits. */
  onWidthChange: (width: number) => void;
}

/**
 * The grip that changes the width of a panel (WAI-ARIA window splitter). Drag it, or use the
 * left and right arrow keys; Home and End go to the limits. Only the grip reacts, not the whole
 * edge, so the 3D view beside it stays free to turn.
 *
 * @param props - Panel, width and limits.
 * @returns The grip, 44 by 88 px.
 */
export function ResizeHandle(props: ResizeHandleProps) {
  const { label, controls, width, min, max, side, onWidthChange } = props;
  const start = useRef<{ x: number; width: number } | null>(null);
  const outward = side === "left" ? 1 : -1;
  const change = (value: number) => {
    onWidthChange(Math.round(Math.min(max, Math.max(min, value))));
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const next = {
      ArrowRight: width + outward * STEP_PX,
      ArrowLeft: width - outward * STEP_PX,
      Home: min,
      End: max,
    }[event.key];
    if (next !== undefined) {
      event.preventDefault();
      change(next);
    }
  };
  const onPointerMove = (event: PointerEvent) => {
    if (start.current !== null) {
      change(start.current.width + outward * (event.clientX - start.current.x));
    }
  };
  const stop = () => {
    start.current = null;
  };
  return (
    <div
      role="separator"
      tabIndex={0}
      aria-orientation="vertical"
      aria-label={label}
      aria-controls={controls}
      aria-valuenow={width}
      aria-valuemin={min}
      aria-valuemax={max}
      onKeyDown={onKeyDown}
      onPointerDown={(event) => {
        // A right click opens the context menu, which keeps the release to itself.
        if (event.button !== 0) {
          return;
        }
        event.currentTarget.setPointerCapture(event.pointerId);
        start.current = { x: event.clientX, width };
      }}
      onPointerMove={onPointerMove}
      onPointerUp={stop}
      onPointerCancel={stop}
      onLostPointerCapture={stop}
      className={cn(
        "focus-ring group flex h-22 w-11 cursor-col-resize touch-none items-center rounded-md",
        side === "left" ? "justify-start pl-1" : "justify-end pr-1",
      )}
    >
      <span
        aria-hidden="true"
        className={
          "h-12 w-1 rounded-full bg-muted-foreground transition-colors duration-[var(--duration-fast)] " +
          "ease-standard group-hover:bg-primary group-active:bg-primary"
        }
      />
    </div>
  );
}
