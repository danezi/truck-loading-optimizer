/**
 * Step-by-step playback of a load plan (SI-02): which step is shown, whether it plays, and how
 * fast. Pure state, so that the keyboard, the buttons and the command palette do the same.
 */
import { useEffect, useReducer, type Dispatch } from "react";

/** Playback speeds, slowest first. */
export const SPEEDS = [0.5, 1, 2] as const;

/** A playback speed. */
export type Speed = (typeof SPEEDS)[number];

/** Time a unit takes to move into place at speed 1 (ms). */
export const MOTION_MS = 1400;

/** Time from one step to the next while playing at speed 1 (ms): the motion and a pause to read. */
export const STEP_MS = 3200;

/** Where the playback stands. */
export interface PlaybackState {
  /** Number of steps. */
  count: number;
  /** Index of the step shown (0 is the first), or `null` for the whole load. */
  current: number | null;
  /** Whether it moves on by itself. */
  playing: boolean;
  /** How fast. */
  speed: Speed;
  /** The steps it plays; others start it again. */
  source?: unknown;
  /** Whether the step shown was reached by moving on by one: its unit then moves into place. */
  entering: boolean;
}

/** What can happen to the playback. */
export type PlaybackAction =
  | { kind: "toggle" }
  | { kind: "pause" }
  | { kind: "next" }
  | { kind: "previous" }
  | { kind: "go"; to: number | null }
  | { kind: "tick" }
  | { kind: "speed"; speed: Speed }
  | { kind: "reset"; count: number; source: unknown; start?: number | null };

/**
 * The playback after an action.
 *
 * Playing from the whole load or from the last step starts again at the first. Stepping forward
 * from the last step shows the whole load; stepping back from the whole load shows the last step.
 * Stepping by hand pauses.
 *
 * @param state - The playback.
 * @param action - What happened.
 * @returns The new playback.
 */
export function playback(state: PlaybackState, action: PlaybackAction): PlaybackState {
  if (action.kind === "reset") {
    return {
      ...state,
      count: action.count,
      source: action.source,
      current: action.start ?? null,
      playing: false,
      entering: false,
    };
  }
  const last = state.count - 1;
  const inRange = (index: number) => Math.min(Math.max(index, 0), last);
  if (state.count === 0) {
    return state;
  }
  switch (action.kind) {
    case "toggle":
      if (state.playing) {
        return { ...state, playing: false };
      }
      return state.current === null || state.current >= last
        ? { ...state, playing: true, current: 0, entering: true }
        : // A motion under way goes on: it must end in its place.
          { ...state, playing: true };
    case "pause":
      return { ...state, playing: false };
    case "next":
      return {
        ...state,
        playing: false,
        current: state.current === null ? 0 : state.current >= last ? null : state.current + 1,
        entering: true,
      };
    case "previous":
      return {
        ...state,
        playing: false,
        current: state.current === null ? last : inRange(state.current - 1),
        entering: false,
      };
    case "go":
      return {
        ...state,
        current: action.to === null ? null : inRange(action.to),
        entering: false,
      };
    case "tick":
      if (!state.playing || state.current === null) {
        return state;
      }
      // The last step stays on screen: the playback ends there.
      return state.current >= last
        ? { ...state, playing: false }
        : { ...state, current: state.current + 1, entering: true };
    case "speed":
      return { ...state, speed: action.speed };
  }
}

/** The playback of the loading steps, shared by the 3D view and the inspector (SI-02). */
export interface StepPlayback {
  /** Where it stands. */
  state: PlaybackState;
  /** Changes it. */
  dispatch: Dispatch<PlaybackAction>;
}

/**
 * Playback state with its timer.
 *
 * @param steps - The steps to play, or `null` for none.
 * @param start - Index of the step shown first, or `null` for the whole load (the default). The
 *   dock mode starts at a step: from its first paint, never at the whole load.
 * @returns The state and its dispatcher.
 */
export function usePlayback(steps: readonly unknown[] | null, start: number | null = null) {
  const count = steps?.length ?? 0;
  const first = start === null || count === 0 ? null : Math.min(Math.max(start, 0), count - 1);
  const [state, dispatch] = useReducer(playback, {
    count,
    source: steps,
    current: first,
    playing: false,
    speed: 1,
    entering: false,
  });
  // Other steps (the plan was loaded or computed again) start from the whole load.
  if (state.source !== steps) {
    dispatch({ kind: "reset", count, source: steps, start: first });
  }
  const { playing, current, speed } = state;
  useEffect(() => {
    if (!playing) {
      return;
    }
    const timer = window.setTimeout(() => {
      dispatch({ kind: "tick" });
    }, STEP_MS / speed);
    return () => {
      window.clearTimeout(timer);
    };
  }, [playing, current, speed]);
  return [state, dispatch] as const;
}

// Keys keep their own meaning where the user types, chooses or moves a control.
const OWN_KEYS = "input, textarea, select, [contenteditable=''], [contenteditable='true']";
const OWN_ARROWS = "[role=slider], [role=listbox], [role=menu], [role=tablist], [role=radiogroup]";
const OWN_SPACE = "button, a[href], summary, [role=button], [role=checkbox], [role=switch]";

/**
 * The playback action of a key press anywhere on the page, if any (SI-02): Space plays or pauses,
 * the arrow keys step. Nothing happens inside a field, a dialog or a control that uses the key
 * itself, nor with a modifier key (those are the app's shortcuts).
 *
 * @param event - The key press.
 * @returns The action, or `null`.
 */
export function keyAction(
  event: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "shiftKey" | "target">,
): PlaybackAction | null {
  if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) {
    return null;
  }
  const target = event.target instanceof Element ? event.target : null;
  if (target?.closest(`${OWN_KEYS}, [role=dialog]`)) {
    return null;
  }
  switch (event.key) {
    case " ":
      return target?.closest(OWN_SPACE) || scrolls(target) ? null : { kind: "toggle" };
    case "ArrowRight":
      return target?.closest(OWN_ARROWS) ? null : { kind: "next" };
    case "ArrowLeft":
      return target?.closest(OWN_ARROWS) ? null : { kind: "previous" };
    default:
      return null;
  }
}

// Space scrolls a focused panel that can scroll: it keeps that meaning.
function scrolls(target: Element | null): boolean {
  return (
    target instanceof HTMLElement &&
    target !== document.body &&
    target.scrollHeight > target.clientHeight
  );
}
