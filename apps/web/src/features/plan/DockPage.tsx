import { ArrowLeft, ArrowRight, BetweenVerticalStart, CircleCheck } from "lucide-react";
import { Suspense, useCallback, useEffect, useId, useMemo, useState, type Dispatch } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router";

import { usePreferences } from "../../app/context";
import { useMediaQuery } from "../../app/media";
import { ApiStatus } from "../../app/ApiStatus";
import { Notice } from "../../app/Notice";
import { MAIN_ID } from "../../app/shell-context";
import { usePageTitle } from "../../app/usePageTitle";
import { Problem } from "../../components/problem";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { Skeleton } from "../../components/ui/skeleton";
import { TONES } from "../../components/ui/tone";
import { formatLength } from "../../lib/units";
import { cn } from "../../lib/utils";
import { bulkheadsOf, standingAt, type SetBulkhead } from "./bulkheads";
import { strapsOf } from "./straps";
import { FlatView } from "./FlatView";
import { followMove, Guard, hasGraphics, loadPicture } from "./LoadView";
import { keyAction, MOTION_MS, usePlayback, type PlaybackAction } from "./playback";
import { usePlan, type LoadedPlan } from "./queries";
import { PlainStep } from "../rental/PlainStep";
import { StepCard } from "./StepPlayer";
import type { LoadingStep, Simulation } from "./steps";

/**
 * The loading bay mode of a plan (ER-01, SI-02, SI-03, ADR-0044): one step at a time on a
 * tablet, with a large step card readable at arm's length, the 3D picture framing the unit, and
 * Previous and Next buttons of 64 px that work with gloves. Nothing else on the screen: no
 * toolbar, no panels. The arrow keys step too, and the screen is kept awake while it is open.
 *
 * The rental flow (LO-06, ADR-0045) uses the same screen for somebody loading a rented van: the
 * step card speaks in everyday words, the end gives tips for holding the load, and the way out
 * leads back to the rental question instead of the planner's workspace.
 *
 * @param props - Which screen.
 * @param props.mode - `dock` for the loading bay (default), `rental` for private users.
 * @returns The dock screen of the plan in the address.
 */
export function DockPage({ mode = "dock" }: { mode?: DockMode }) {
  const { planId = "" } = useParams();
  return <DockScreen key={planId} planId={planId} mode={mode} />;
}

/** The loading bay of a company, or a private user loading a rented van. */
export type DockMode = "dock" | "rental";

// Where the way out leads, and the words of the screen, per mode.
function exitPath(mode: DockMode, planId: string): string {
  return mode === "rental" ? "/rent" : planPath(planId);
}

function DockScreen({ planId, mode }: { planId: string; mode: DockMode }) {
  const { t } = useTranslation();
  const { data: view, error, retry, retrying } = usePlan(planId);
  const name = view?.answer.plan.name ?? t("plan.title");
  usePageTitle(`${mode === "rental" ? t("rental.stepsTitle") : t("dock.title")} · ${name}`);
  useWakeLock();
  // A private user never sees the planner's screen: only a plan that loads everything is shown
  // as their steps, never one with things left out (ADR-0045).
  const simulation =
    mode === "rental" && view?.answer.status !== "validated" ? null : (view?.simulation ?? null);
  return (
    <div className="flex h-dvh flex-col gap-3 bg-background p-3 text-foreground">
      <header className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2">
        <Button asChild size="lg" variant="secondary">
          <Link to={exitPath(mode, planId)}>
            <ArrowLeft aria-hidden="true" />
            {mode === "rental" ? t("rental.exit") : t("dock.exit")}
          </Link>
        </Button>
        <h1 className="min-w-0 truncate text-2xl font-bold">{name}</h1>
        {/* Only when something is wrong: no network, or no answer from the server (NF-04). */}
        <ApiStatus compact variant="dock" />
      </header>
      <main id={MAIN_ID} tabIndex={-1} className="flex min-h-0 flex-1 flex-col outline-none">
        {view === undefined ? (
          error === null ? (
            <div role="status" aria-busy="true" className="flex flex-1 flex-col gap-3">
              <span className="sr-only">{t("plan.loading")}</span>
              <div className="grid min-h-0 flex-1 gap-3 portrait:grid-rows-2 landscape:grid-cols-2">
                <Skeleton className="h-full w-full bg-surface" />
                <Skeleton className="h-full w-full bg-surface" />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <Skeleton className="h-16 bg-surface" />
                <Skeleton className="h-16 bg-surface" />
              </div>
            </div>
          ) : (
            <Problem error={error} onRetry={retry} retrying={retrying} />
          )
        ) : simulation === null || simulation.steps.length === 0 ? (
          <Alert
            tone="danger"
            title={mode === "rental" ? t("rental.noSteps") : t("dock.noSteps")}
            action={
              <Button asChild size="lg">
                <Link to={exitPath(mode, planId)}>
                  <ArrowLeft aria-hidden="true" />
                  {mode === "rental" ? t("rental.exit") : t("dock.backToPlan")}
                </Link>
              </Button>
            }
          />
        ) : (
          <DockSteps view={view} simulation={simulation} planId={planId} mode={mode} />
        )}
      </main>
      <Notice rental={mode === "rental"} />
    </div>
  );
}

function planPath(planId: string): string {
  return `/plans/${encodeURIComponent(planId)}`;
}

// The step is in the address (`?step=12`, or `done`): a reload, a dropped tab or a tap on the way
// out and back never sends the loader back to the first item.
function stepFromAddress(value: string | null, count: number): number | null {
  if (value === "done") {
    return null;
  }
  const rank = Number(value ?? "1");
  return Number.isInteger(rank) ? Math.min(Math.max(rank, 1), count) - 1 : 0;
}

function DockSteps({
  view,
  simulation,
  planId,
  mode,
}: {
  view: LoadedPlan;
  simulation: Simulation;
  planId: string;
  mode: DockMode;
}) {
  const { t } = useTranslation();
  const [address, setAddress] = useSearchParams();
  const count = simulation.steps.length;
  // The dock starts where the address says, by default at the first step, not the whole load.
  const [start] = useState(() => stepFromAddress(address.get("step"), count));
  const [state, dispatch] = usePlayback(simulation.steps, start);
  const { current } = state;
  const shown = current === null ? "done" : String(current + 1);
  useEffect(() => {
    if (address.get("step") !== shown) {
      setAddress({ step: shown }, { replace: true });
    }
  }, [address, shown, setAddress]);
  useStepKeys(dispatch, current === null);
  const step = current === null ? null : (simulation.steps[current] ?? null);
  const rank = current === null ? count : current + 1;
  // Private users count things, not goods (LO-06).
  const words =
    mode === "rental"
      ? ({ itemOf: "rental.itemOf", allLoaded: "rental.allLoaded" } as const)
      : ({ itemOf: "dock.itemOf", allLoaded: "dock.allLoaded" } as const);
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      <div
        className={cn(
          "grid min-h-0 flex-1 gap-3 landscape:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]",
          // On a phone the card gets more room: its first lines are what to do.
          mode === "rental"
            ? "portrait:grid-rows-[minmax(12rem,1fr)_minmax(0,2fr)]"
            : "portrait:grid-rows-[minmax(16rem,2fr)_minmax(0,3fr)]",
        )}
      >
        <div className="min-h-0 portrait:order-2">
          {step === null ? (
            <Finished count={count} mode={mode} bulkheads={simulation.bulkheadsAfter} />
          ) : mode === "rental" ? (
            <PlainStep simulation={simulation} step={step} className="h-full" />
          ) : (
            <StepCard
              simulation={simulation}
              step={step}
              size="dock"
              className="h-full border-2 border-border"
            />
          )}
        </div>
        <DockPicture view={view} stepIndex={state.current} entering={state.entering} step={step} />
      </div>
      <nav aria-label={t("dock.steps")} className="grid shrink-0 grid-cols-2 gap-4">
        <Button
          size="lg"
          variant="secondary"
          className={DOCK_BUTTON}
          // Stays in place at the first step: the focus must not fall to the page.
          aria-disabled={state.current === 0 ? true : undefined}
          onClick={() => {
            if (state.current !== 0) {
              dispatch({ kind: "previous" });
            }
          }}
        >
          <ArrowLeft aria-hidden="true" />
          {t("dock.previous")}
        </Button>
        {step === null ? (
          // At the end the way forward is the plan, never a button that does nothing.
          <Button asChild size="lg" className={DOCK_BUTTON}>
            <Link to={exitPath(mode, planId)}>
              <CircleCheck aria-hidden="true" />
              {mode === "rental" ? t("rental.done") : t("dock.backToPlan")}
            </Link>
          </Button>
        ) : (
          <Button
            size="lg"
            className={DOCK_BUTTON}
            onClick={() => {
              dispatch({ kind: "next" });
            }}
          >
            {current === count - 1
              ? mode === "rental"
                ? t("rental.finish")
                : t("dock.finish")
              : t("dock.next")}
            <ArrowRight aria-hidden="true" />
          </Button>
        )}
      </nav>
      <div
        role="progressbar"
        aria-label={t("dock.progress")}
        aria-valuemin={1}
        aria-valuemax={count}
        aria-valuenow={rank}
        aria-valuetext={
          step === null ? t(words.allLoaded, { count }) : t(words.itemOf, { rank, count })
        }
        className="flex shrink-0 items-center gap-4"
      >
        <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
          <div
            className="h-full rounded-full bg-primary"
            style={{ width: `${String((rank / count) * 100)}%` }}
          />
        </div>
        <p className="text-xl font-semibold tabular-nums" aria-hidden="true">
          {step === null ? t(words.allLoaded, { count }) : t(words.itemOf, { rank, count })}
        </p>
      </div>
    </div>
  );
}

// 64 px high, one visible border; a button with nothing to do is faded, so a glove that taps it
// does not wonder whether the tablet hangs.
const DOCK_BUTTON =
  "h-16 text-xl aria-disabled:cursor-not-allowed aria-disabled:opacity-50 aria-disabled:shadow-none";

// Tips for holding the load in a rented van, in the order of loading (LO-06). Plain words; the
// load securing itself is the driver's duty and is never called done.
// Each tip is a check the driver can tick, ending with the doors.
const RENTAL_TIPS = ["tight", "fill", "strap", "appliances", "doors", "check", "drive"] as const;

function Finished({
  count,
  mode,
  bulkheads,
}: {
  count: number;
  mode: DockMode;
  bulkheads: readonly SetBulkhead[];
}) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const titleId = useId();
  const title =
    mode === "rental" ? t("rental.allLoaded", { count }) : t("dock.allLoaded", { count });
  return (
    <section
      aria-labelledby={titleId}
      // It scrolls on a small phone: the keyboard must reach it (WCAG 2.1.1).
      tabIndex={0}
      className="focus-ring flex h-full flex-col justify-center-safe gap-4 overflow-y-auto rounded-lg border-2 border-border bg-surface p-6 text-surface-foreground"
    >
      {/* One short line is announced, not the whole list of tips. */}
      <p role="status" className="sr-only">
        {title}
      </p>
      <h2 id={titleId} className="flex items-center gap-3 text-3xl font-bold">
        <CircleCheck aria-hidden="true" className="size-9 shrink-0 text-success" />
        {title}
      </h2>
      {mode === "rental" ? (
        <>
          <p className="text-lg font-semibold">{t("rental.tipsTitle")}</p>
          <ul className="grid list-disc gap-2 pl-6 text-lg">
            {RENTAL_TIPS.map((tip) => (
              <li key={tip}>{t(`rental.tips.${tip}`)}</li>
            ))}
          </ul>
        </>
      ) : (
        <>
          {/* A bulkhead with nothing behind it is set now: still said after the last step. */}
          {bulkheads.length > 0 && (
            <div
              role="note"
              aria-label={t("steps.bulkhead")}
              className={cn(
                "flex items-start gap-3 rounded-md border border-l-4 bg-surface px-4 py-3",
                TONES.info.border,
              )}
            >
              <BetweenVerticalStart
                aria-hidden="true"
                className={cn("mt-0.5 size-8 shrink-0", TONES.info.text)}
              />
              <div className="grid gap-2 tabular-nums">
                {bulkheads.map((bulkhead) => (
                  <div key={bulkhead.label}>
                    <p className="text-2xl font-bold">
                      {t("steps.bulkheadSet", { label: bulkhead.label })}
                    </p>
                    <p className="text-lg">
                      {t("steps.bulkheadAfter", {
                        distance: formatLength(Math.round(bulkhead.xCm * 10) / 10, units, language),
                      })}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
          <p className="text-lg">{t("dock.finished")}</p>
        </>
      )}
    </section>
  );
}

// The 3D picture follows the steps; without 3D graphics the drawing shows what is on board.
function DockPicture({
  view,
  stepIndex,
  entering,
  step,
}: {
  view: LoadedPlan;
  stepIndex: number | null;
  entering: boolean;
  step: LoadingStep | null;
}) {
  const { t } = useTranslation();
  const [PlanScene] = useState(loadPicture);
  const [failed, setFailed] = useState(false);
  const [ready, setReady] = useState(false);
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const { vehicle, tractor } = view.answer.plan;
  const { length_cm, width_cm, height_cm } = vehicle.interior;
  const bulkheads = useMemo(() => bulkheadsOf(view.answer), [view.answer]);
  const straps = useMemo(() => strapsOf(view.answer), [view.answer]);
  // The unit of the step and what it rests on are outlined, as in the workspace (CF-02).
  const highlight = useMemo(
    () => ({
      chosen: new Set(step === null ? [] : [step.box.id]),
      // Step n loads the n-th unit of the plan: `boxes` is in loading order, as the workspace
      // assumes too.
      support: new Set((step?.support ?? []).flatMap((rank) => view.boxes[rank - 1]?.id ?? [])),
    }),
    [step, view.boxes],
  );
  const move = useMemo(
    () => followMove(step?.box ?? null, length_cm, width_cm, height_cm),
    [step, length_cm, width_cm, height_cm],
  );
  const giveUp = useCallback(() => {
    setFailed(true);
  }, []);
  const done = useCallback(() => {
    setReady(true);
  }, []);
  const ignore = useCallback(() => undefined, []);
  const label = t("view.description", {
    view: t("scene.title"),
    vehicle: vehicle.name,
    units: view.boxes.length,
  });
  if (!hasGraphics() || failed) {
    const onBoard = stepIndex === null ? view.boxes : view.boxes.slice(0, stepIndex + 1);
    return (
      <div className="min-h-0 overflow-auto rounded-lg border-2 border-border bg-surface p-3">
        <FlatView
          vehicle={vehicle.name}
          interior={[length_cm, width_cm, height_cm]}
          boxes={onBoard}
          marks={{ chosen: highlight.chosen, dimmed: null }}
          bulkheads={standingAt(bulkheads, stepIndex, view.boxes.length)}
        />
      </div>
    );
  }
  return (
    <figure className="relative min-h-0 overflow-hidden rounded-lg border-2 border-border">
      <div role="img" aria-label={label} data-ready={ready} className="scene-fade absolute inset-0">
        <Guard onError={giveUp}>
          <Suspense fallback={null}>
            <PlanScene
              vehicle={vehicle}
              tractor={tractor ?? null}
              boxes={view.boxes}
              highlight={highlight}
              dimmed={null}
              onSelect={ignore}
              walls="open"
              sectionCm={null}
              sliceFromCm={null}
              move={move}
              onFree={ignore}
              onReady={done}
              onLost={giveUp}
              stepIndex={stepIndex}
              entering={entering}
              motionMs={reducedMotion ? 0 : MOTION_MS}
              centre={null}
              tints={null}
              stopLabels
              volumes={null}
              bulkheads={bulkheads}
              straps={straps}
              steps={view.boxes.length}
            />
          </Suspense>
        </Guard>
      </div>
      {!ready && (
        <div role="status" className="absolute inset-0 grid place-items-center text-lg">
          {t("scene.loading")}
        </div>
      )}
    </figure>
  );
}

// The arrow keys step, as in the workspace; Space does nothing here: the dock does not play. At
// the end, as the Next button, the right arrow does nothing: the load is not started again.
function useStepKeys(dispatch: Dispatch<PlaybackAction>, finished: boolean): void {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const action = event.defaultPrevented ? null : keyAction(event);
      if ((action?.kind === "next" && !finished) || action?.kind === "previous") {
        event.preventDefault();
        dispatch(action);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [dispatch, finished]);
}

// A tablet must not go dark between two items. Where the browser cannot keep the screen awake,
// nothing changes: the dock still works.
function useWakeLock(): void {
  useEffect(() => {
    if (!("wakeLock" in navigator)) {
      return;
    }
    let lock: WakeLockSentinel | null = null;
    let ended = false;
    const take = () => {
      if (document.visibilityState !== "visible") {
        return;
      }
      navigator.wakeLock.request("screen").then(
        (taken) => {
          if (ended) {
            void taken.release();
          } else {
            lock = taken;
          }
        },
        // Not allowed here (battery saver, no user gesture yet): the dock works without it,
        // the screen may only dim sooner. Nothing to tell the loader.
        () => undefined,
      );
    };
    take();
    // The browser lets go of it when the page is hidden; it is taken again on return.
    document.addEventListener("visibilitychange", take);
    return () => {
      ended = true;
      document.removeEventListener("visibilitychange", take);
      void lock?.release();
    };
  }, []);
}
