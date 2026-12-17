/**
 * Arrangement of the plan workspace: which panels are open, how wide they are, and how the load is
 * shown.
 *
 * Kept in the browser's local storage like the preferences (a display choice, no personal data).
 */
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

/** A side panel of the workspace. */
export type PanelSide = "left" | "right";

/** Limits of the panel widths in px, and the widths to start with (ADR-0036). */
export const PANEL_WIDTH = { min: 240, max: 480, left: 296, right: 304 } as const;

/** State of one panel. */
export interface PanelState {
  /** Whether it is shown. */
  open: boolean;
  /** Width in px, within {@link PANEL_WIDTH}. */
  width: number;
}

/** How the load is shown: in 3D, or drawn from the side and from above. */
export type LoadViewMode = "scene" | "drawing";

/** The arrangement and its setters. */
export interface Workspace {
  /** How the load is shown. */
  view: LoadViewMode;
  /** Show the load in another way. */
  setView: (view: LoadViewMode) => void;
  /** The load list. */
  left: PanelState;
  /** The inspector. */
  right: PanelState;
  /** Show or hide a panel. */
  toggle: (side: PanelSide) => void;
  /** Show a panel. */
  open: (side: PanelSide) => void;
  /** Change a panel's width; values outside the limits are moved to the limit. */
  setWidth: (side: PanelSide, width: number) => void;
  /** Both panels open at their first widths; the view stays. */
  reset: () => void;
}

/** Key of the arrangement in local storage. */
export const WORKSPACE_KEY = "tlo.workspace";

const initial = () => ({
  left: { open: true, width: PANEL_WIDTH.left },
  right: { open: true, width: PANEL_WIDTH.right },
});

function limited(width: number): number {
  return Math.round(Math.min(PANEL_WIDTH.max, Math.max(PANEL_WIDTH.min, width)));
}

// Stored values are never trusted (CLAUDE.md 2.5): anything unexpected keeps the default.
function restored(stored: unknown, fallback: PanelState): PanelState {
  if (typeof stored !== "object" || stored === null) {
    return fallback;
  }
  const { open, width } = stored as Partial<Record<string, unknown>>;
  return {
    open: typeof open === "boolean" ? open : fallback.open,
    width: typeof width === "number" && Number.isFinite(width) ? limited(width) : fallback.width,
  };
}

/**
 * Create the workspace store.
 *
 * @returns A Zustand store hook, persisted in local storage.
 */
export function createWorkspace() {
  return create<Workspace>()(
    persist(
      (set) => ({
        ...initial(),
        view: "scene",
        setView: (view) => {
          set({ view });
        },
        toggle: (side) => {
          set((state) => ({ [side]: { ...state[side], open: !state[side].open } }));
        },
        open: (side) => {
          set((state) => ({ [side]: { ...state[side], open: true } }));
        },
        setWidth: (side, width) => {
          set((state) => ({ [side]: { ...state[side], width: limited(width) } }));
        },
        reset: () => {
          set(initial());
        },
      }),
      {
        name: WORKSPACE_KEY,
        version: 1,
        // createJSONStorage turns a throwing getter into "no persistence".
        storage: createJSONStorage(() => localStorage),
        partialize: ({ left, right, view }) => ({ left, right, view }),
        merge: (stored, current) => {
          const value = (stored ?? {}) as Partial<Record<string, unknown>>;
          return {
            ...current,
            left: restored(value.left, current.left),
            right: restored(value.right, current.right),
            view: value.view === "drawing" ? "drawing" : current.view,
          };
        },
      },
    ),
  );
}

/** The workspace store type. */
export type WorkspaceStore = ReturnType<typeof createWorkspace>;
