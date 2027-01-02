import {
  BetweenVerticalEnd,
  BetweenVerticalStart,
  CircleX,
  Crosshair,
  Focus,
  Link2,
  Pause,
  Layers,
  Play,
  Shield,
  SkipBack,
  SkipForward,
  X,
} from "lucide-react";
import { useEffect, useId, useMemo, type Dispatch } from "react";
import { useTranslation } from "react-i18next";

import { useCommands, type Command } from "../../app/commands";
import { usePreferences } from "../../app/context";
import { Button } from "../../components/ui/button";
import { Slider } from "../../components/ui/slider";
import { StopMark } from "../../components/ui/stop-mark";
import { TONES } from "../../components/ui/tone";
import { Tooltip } from "../../components/ui/tooltip";
import { cn } from "../../lib/utils";
import { formatLength, formatMass, formatSize } from "../../lib/units";
import { barText } from "./bars";
import { keyAction, SPEEDS, type PlaybackAction, type PlaybackState } from "./playback";
import {
  marginLength,
  placeText,
  strapPlaceText,
  WALLS,
  type LoadingStep,
  type Simulation,
} from "./steps";
import { tensionText } from "./straps";

/** Finding codes shown under "Handling" rather than "Securing" (ST-04, ADR-0060). */
const HANDLING_CODES: ReadonlySet<string> = new Set(["ergonomic_height", "ergonomics_not_checked"]);

/** How a strap is applied, in this order (ADR-0079 section 5): keys under `steps.strapGuide`. */
const STRAP_GUIDE = ["ratchet", "edges", "tension", "doors", "retension"] as const;

/** Props of {@link PlaybackBar}. */
export interface PlaybackBarProps {
  /** The playback. */
  state: PlaybackState;
  /** Changes it. */
  dispatch: Dispatch<PlaybackAction>;
  /** Whether the camera frames each step (cinematic) or stays where the user puts it (expert). */
  follow: boolean;
  /** Called with the other camera mode. */
  onFollowChange: (follow: boolean) => void;
}

/**
 * Controls of the step-by-step playback (SI-02): back, play or pause, forward, the timeline, the
 * speed and the camera mode. Space and the arrow keys work anywhere on the page outside fields,
 * and every control is in the command palette too.
 *
 * @param props - Playback and camera mode.
 * @returns The bar.
 */
export function PlaybackBar({ state, dispatch, follow, onFollowChange }: PlaybackBarProps) {
  const { t } = useTranslation();
  const { count, current, playing, speed } = state;
  usePlaybackKeys(dispatch);
  const commands = useMemo<Command[]>(() => {
    const group = t("steps.controls");
    const run = (action: PlaybackAction) => () => {
      dispatch(action);
    };
    return [
      {
        id: "steps.toggle",
        group,
        label: `${t("steps.play")} / ${t("steps.pause")}`,
        run: run({ kind: "toggle" }),
      },
      { id: "steps.next", group, label: t("steps.next"), run: run({ kind: "next" }) },
      { id: "steps.previous", group, label: t("steps.previous"), run: run({ kind: "previous" }) },
      { id: "steps.whole", group, label: t("steps.whole"), run: run({ kind: "go", to: null }) },
      {
        id: "steps.follow",
        group,
        label: t("steps.follow"),
        current: follow,
        run: () => {
          onFollowChange(!follow);
        },
      },
    ];
  }, [t, dispatch, follow, onFollowChange]);
  useCommands(commands);
  const language = usePreferences((p) => p.language);
  const position = current === null ? count : current + 1;
  const icon = (
    label: string,
    Icon: typeof Play,
    action: PlaybackAction,
    options: { big?: boolean; off?: boolean } = {},
  ) => (
    <Tooltip text={label}>
      <Button
        variant={options.big ? "primary" : "ghost"}
        size="icon"
        aria-label={label}
        // Stays in place when it has nothing to do: the focus must not fall to the page.
        aria-disabled={options.off ? true : undefined}
        className={cn(options.big && "rounded-full", "aria-disabled:opacity-50")}
        onClick={() => {
          if (!options.off) {
            dispatch(action);
          }
        }}
      >
        <Icon aria-hidden="true" />
      </Button>
    </Tooltip>
  );
  // Laid out by the width of the view, not of the window: one row when there is room, else the
  // timeline above the buttons.
  return (
    <div className="@container">
      <div
        role="group"
        aria-label={t("steps.controls")}
        className="grid gap-1 rounded-lg bg-surface px-2 py-1 text-surface-foreground shadow-panel @5xl:flex @5xl:items-center @5xl:gap-x-3"
      >
        <div className="min-w-0 px-2 @5xl:order-2 @5xl:flex-1 @5xl:px-0">
          <Slider
            label={t("steps.timeline")}
            min={1}
            max={count}
            step={1}
            value={position}
            valueText={
              current === null
                ? t("steps.wholeLoad", { count })
                : t("steps.stepOf", { rank: position, count })
            }
            onValueChange={(value) => {
              dispatch({ kind: "go", to: value - 1 });
            }}
          />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-x-2 @5xl:contents">
          <div className="flex items-center @5xl:order-1">
            {icon(t("steps.previous"), SkipBack, { kind: "previous" })}
            {icon(
              playing ? t("steps.pause") : t("steps.play"),
              playing ? Pause : Play,
              {
                kind: "toggle",
              },
              { big: true },
            )}
            {icon(t("steps.next"), SkipForward, { kind: "next" })}
          </div>
          <div
            role="group"
            aria-label={t("steps.speed")}
            className="flex items-center @5xl:order-3"
          >
            {SPEEDS.map((value) => (
              <Button
                key={value}
                variant="ghost"
                aria-pressed={speed === value}
                className="min-w-11 px-2 tabular-nums aria-pressed:bg-accent aria-pressed:text-accent-foreground aria-pressed:underline aria-pressed:decoration-2 aria-pressed:underline-offset-8"
                onClick={() => {
                  dispatch({ kind: "speed", speed: value });
                }}
              >
                {t("steps.speedValue", { speed: new Intl.NumberFormat(language).format(value) })}
              </Button>
            ))}
          </div>
          <div className="flex items-center @5xl:order-4">
            <Tooltip text={t("steps.follow")}>
              <Button
                variant="ghost"
                aria-pressed={follow}
                className="px-3 aria-pressed:bg-accent aria-pressed:text-accent-foreground aria-pressed:underline aria-pressed:decoration-2 aria-pressed:underline-offset-8"
                onClick={() => {
                  onFollowChange(!follow);
                }}
              >
                <Focus aria-hidden="true" />
                {t("steps.followShort")}
              </Button>
            </Tooltip>
            {icon(t("steps.whole"), X, { kind: "go", to: null }, { off: current === null })}
          </div>
        </div>
      </div>
    </div>
  );
}

function usePlaybackKeys(dispatch: Dispatch<PlaybackAction>): void {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented) {
        return;
      }
      const action = keyAction(event);
      if (action === null) {
        return;
      }
      // Space would scroll the page, the arrows too.
      event.preventDefault();
      if (!event.repeat || action.kind !== "toggle") {
        dispatch(action);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [dispatch]);
}

/** Props of {@link StepCard}. */
export interface StepCardProps {
  /** The plan's steps. */
  simulation: Simulation;
  /** The step shown. */
  step: LoadingStep;
  /** Whether the playback runs: the step is then not announced. */
  playing?: boolean;
  /** Additional classes, e.g. to place it over the picture. */
  className?: string;
  /**
   * `panel` for the workspace; `dock` for the loading bay (ER-01): larger text readable at arm's
   * length, and every line in the full text colour for high contrast.
   */
  size?: "panel" | "dock";
}

// Typography of the two sizes; the dock never uses the muted colour (contrast at the bay).
const CARD = {
  panel: {
    card: "p-4 text-sm",
    count: "text-xs font-medium text-muted-foreground",
    small: "text-xs text-muted-foreground",
    term: "text-xs font-medium text-muted-foreground",
    title: "text-base font-semibold",
    position: "text-base font-medium",
    gap: "gap-3",
  },
  dock: {
    card: "p-6 text-lg",
    // The step count is the headline at the bay: read first, from arm's length.
    count: "text-2xl font-bold",
    small: "text-base",
    term: "text-base font-semibold uppercase tracking-wide",
    title: "text-3xl font-bold",
    position: "text-2xl font-bold",
    gap: "gap-5",
  },
} as const;

/**
 * The instruction of one loading step (SI-03): where the unit goes, how it is turned, what it rests
 * on and how the voids next to it are filled. Every statement comes from the server's check;
 * "no void" is never said when voids were not checked, and "secured" is never said.
 *
 * @param props - Steps and the step.
 * @returns The card; screen readers hear it when the step changes.
 */
export function StepCard({
  simulation,
  step,
  playing = false,
  className,
  size = "panel",
}: StepCardProps) {
  const look = CARD[size];
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const length = (cm: number) => formatLength(Math.round(cm * 10) / 10, units, language);
  const list = (ranks: readonly number[]) => ranks.join(", ");
  const position = placeText(step.box.origin, step.onFloor, t, length, language);
  const securing: string[] = [
    ...step.hints.map((hint) =>
      t("steps.hint", {
        size: length(hint.size_cm),
        towards: hint.bulkhead
          ? t("steps.towards.bulkhead", { label: hint.bulkhead })
          : hint.other_rank === null
            ? t(`steps.towards.${towardsKey(hint.wall)}`)
            : t("steps.towards.step", { rank: hint.other_rank }),
        measure: t(`steps.measure.${hint.kind}`),
      }),
    ),
    ...(step.laterHints.length === 0
      ? []
      : [
          t(step.laterHints.length === 1 ? "steps.laterHintsOne" : "steps.laterHintsMany", {
            list: list(step.laterHints),
          }),
        ]),
  ];
  // Ergonomic findings describe handling, not securing (ST-04, ADR-0060).
  const securingFindings = step.findings.filter((finding) => !HANDLING_CODES.has(finding.code));
  const handlingFindings = step.findings.filter((finding) => HANDLING_CODES.has(finding.code));
  // "No void" only when the check ran and nothing concerns how this unit is secured (AR-03, DM-03).
  const quiet =
    step.hints.length === 0 && securingFindings.length === 0 && step.laterHints.length === 0;
  const findingItem = (finding: (typeof step.findings)[number], index: number) => {
    // An icon and a hidden word carry the severity too, not the colour alone (ER-04).
    const tone = TONES[finding.severity === "error" ? "danger" : "warning"];
    const Icon = tone.icon;
    return (
      <li key={`${finding.code} ${String(index)}`}>
        <span className={cn("font-medium", tone.text)}>
          <Icon
            aria-hidden="true"
            className={cn("mr-1 inline align-[-2px]", size === "dock" ? "size-5" : "size-4")}
          />
          <span className="sr-only">{t(`steps.severity.${finding.severity}`)}: </span>
          {t(`finding.${finding.code}`)}
        </span>
        <span className={cn("block", look.small)}>{finding.message}</span>
      </li>
    );
  };
  const { handling } = step;
  const flags = [
    ...(handling.thisSideUp ? [t("steps.thisSideUp")] : []),
    ...(handling.nothingOnTop ? [t("steps.nothingOnTop")] : []),
    handling.fragility === null
      ? t("steps.fragilityUnknown")
      : t("steps.fragility", { level: t(`fragility.${handling.fragility}`) }),
    ...(handling.unNumber === null ? [] : [t("steps.dangerous", { un: handling.unNumber })]),
  ];
  const titleId = useId();
  const heading = t("steps.stepOf", { rank: step.rank, count: simulation.steps.length });
  // The bulkheads to set before this unit, and after the last one those with nothing behind
  // them (TE-02, ADR-0062): an action for the loader, so it comes before the unit's place.
  const last = step.rank === simulation.steps.length;
  const bulkheadActions = [
    ...step.bulkheads.map((bulkhead) => ({
      title: t("steps.bulkheadSet", { label: bulkhead.label }),
      detail: t("steps.bulkheadBefore", { distance: length(bulkhead.xCm) }),
    })),
    ...(last ? simulation.bulkheadsAfter : []).map((bulkhead) => ({
      title: t("steps.bulkheadSet", { label: bulkhead.label }),
      detail: t("steps.bulkheadAfter", { distance: length(bulkhead.xCm) }),
    })),
  ];
  // Top-over straps to apply once this unit is in (ADR-0079 section 5): after the unit's place.
  const strapActions = step.straps.map((strap) => ({
    title: t("steps.strapHere", { number: strap.number }),
    detail: t("steps.strapAt", {
      distance: length(strap.xCm),
      left: length(strap.left[0]),
      right: length(strap.right[0]),
    }),
    stf: tensionText(strap, t, language),
    // Put on with the strap, on each top edge it bears on (AR-06, ADR-0083).
    edges:
      strap.edgeProtectors.length === 0
        ? null
        : t("steps.strapEdges", {
            units: new Intl.ListFormat(language, { type: "conjunction" }).format(
              strap.edgeProtectors.map((edge) =>
                t("steps.strapEdgeUnit", {
                  step:
                    simulation.steps.find((other) => other.box.id === edge.unitId)?.rank ??
                    edge.unitId,
                  purpose: t(`steps.strapEdgePurpose.${edge.purpose}`),
                }),
              ),
            ),
          }),
    problem:
      strap.problem === null
        ? null
        : `${t("steps.strapProblem", { problem: strap.problem.replace(/\.$/, "") })}. ${t("steps.strapProblemAction")}`,
  }));
  // With edge protectors listed, the guide names their length instead of a generic reminder.
  const protectedStraps = step.straps.some((strap) => strap.edgeProtectors.length > 0);
  const strapTone = TONES[strapActions.some((a) => a.problem !== null) ? "danger" : "warning"];
  // Equipment laid before the unit goes in (AR-06, ADR-0082 rule 8): a required action, so it
  // comes before the unit's place like a bulkhead, with the footprint the mat must cover.
  const matActions = step.equipment
    .filter((kind) => kind === "anti_slip_mat")
    .map(() => ({
      title: t("steps.matFirst"),
      detail: t("steps.matUnder", {
        length: length(step.box.size[0]),
        width: length(step.box.size[1]),
      }),
    }));
  // A mat the check cannot use (an `equipment` error on this unit) turns the note red, as a
  // strap without credit does: never shown as an ordinary action.
  const matProblems = step.findings
    .filter((finding) => finding.code === "equipment")
    .map((finding) => finding.message);
  const matTone = TONES[matProblems.length > 0 ? "danger" : "warning"];
  // Locking bars to set once this unit is in (AR-06, ADR-0084 section 8): after the straps, as
  // the validator reads them; a bar it cannot use turns the note red.
  const barActions = step.lockingBars.map((bar) => ({
    title: t("steps.barHere", { number: bar.number }),
    detail:
      bar.xCm === null
        ? t("steps.barBehind", { steps: list(bar.steps), count: bar.steps.length })
        : t("steps.barAt", {
            steps: list(bar.steps),
            count: bar.steps.length,
            distance: length(bar.xCm),
          }),
    ...(bar.problem === null
      ? barText(bar, t, length, language, "steps")
      : { rail: null, force: null, board: null }),
    // Said where the crew acts: an assumed centre of gravity moves the bar to the top (DM-03).
    centre: bar.assumedCentre.length > 0 ? t("steps.barCentre") : null,
    problem:
      bar.problem === null
        ? null
        : `${t("steps.barProblem", { problem: bar.problem.replace(/\.$/, "") })}. ${t("steps.barProblemAction")}`,
  }));
  const barTone = TONES[barActions.some((a) => a.problem !== null) ? "danger" : "warning"];
  // The truck drives on after a stop: a bar taken out to unload goes back (ADR-0084 section 9).
  const barBack = step.lockingBars.some((bar) => bar.putBack);
  const strapPlace =
    step.strapPlacement === null
      ? null
      : strapPlaceText(step.strapPlacement, t, length, "steps", (cm) =>
          marginLength(cm, units, language),
        );
  const margin = (step.strapPlacement?.toleranceCm ?? 0) > 0 && step.strapPlacement?.floor;
  // A condition of the strap credit (ADR-0081), needed before the unit is set down: on the dock
  // above the strap note so that it is seen without scrolling (ER-01), in the panel under the
  // position and its measuring note. Its tone follows the strap note's.
  const strapPlaceLine = strapPlace !== null && (
    <div className={cn("tabular-nums", size === "dock" ? "mb-3" : "mt-1")}>
      <p
        className={cn(
          "flex items-start",
          size === "dock" ? "gap-2 text-xl font-semibold" : "gap-1 font-medium",
        )}
      >
        <Crosshair
          aria-hidden="true"
          className={cn("mt-0.5 shrink-0", strapTone.text, size === "dock" ? "size-6" : "size-4")}
        />
        {strapPlace}
      </p>
      {margin && <p className={look.small}>{t("steps.strapPlace.assumption")}</p>}
    </div>
  );
  return (
    <section
      aria-labelledby={titleId}
      // It scrolls when the text is longer than its room: the keyboard must reach it (WCAG 2.1.1).
      tabIndex={0}
      className={cn(
        "focus-ring max-h-full overflow-y-auto rounded-lg bg-surface text-surface-foreground shadow-panel",
        look.card,
        className,
      )}
    >
      {/* One short line for screen readers, and none while it plays: a whole card every few
          seconds would drown everything else. */}
      <p className="sr-only" aria-live="polite">
        {playing
          ? ""
          : // What must be done first is said first (TE-02).
            [
              ...bulkheadActions.map(({ title, detail }) => `${title}. ${detail}`),
              ...matActions.map(
                ({ title, detail }) => `${title}. ${detail}. ${t("steps.matCondition")}`,
              ),
              ...matProblems.map((problem) => `${t("steps.severity.error")}: ${problem}`),
              `${heading}, ${step.name}: ${position}.`,
              ...(strapPlace === null ? [] : [`${strapPlace}.`]),
              ...(strapActions.length > 0 ? [`${t("steps.strap")}:`] : []),
              ...strapActions.map(({ title, detail, stf, edges, problem }) =>
                [title, detail, stf, edges, problem].filter((part) => part !== null).join(". "),
              ),
              ...(barActions.length > 0 ? [`${t("steps.bar")}:`] : []),
              ...barActions.map(({ title, detail, rail, centre, force, board, problem }) =>
                [title, detail, rail, centre, force, board, problem]
                  .filter((part) => part !== null)
                  .join(". "),
              ),
              ...(barActions.length > 0 ? [t("steps.barGuide")] : []),
              ...(barBack ? [t("steps.barBack")] : []),
            ].join(" ")}
      </p>
      <header className="mb-3 flex items-start gap-2">
        {step.stop !== null && <StopMark number={step.stop} />}
        <div className="min-w-0">
          <p className={cn(look.count, "tabular-nums")}>
            {heading}
            {step.stop !== null && ` · ${t("steps.stop", { stop: step.stopName ?? step.stop })}`}
          </p>
          <h3 id={titleId} className={look.title}>
            {step.name}
          </h3>
          <p className={cn(look.small, "tabular-nums")}>
            {t("steps.size", {
              size: formatSize(step.box.size, units, language),
              mass: formatMass(step.massKg, units, language),
            })}
          </p>
        </div>
      </header>
      {bulkheadActions.length > 0 && (
        <div
          role="note"
          aria-label={t("steps.bulkhead")}
          className={cn(
            "mb-3 flex items-start rounded-md border border-l-4 bg-surface",
            size === "dock" ? "gap-3 px-4 py-3" : "gap-2 px-3 py-2",
            TONES.info.border,
          )}
        >
          <BetweenVerticalStart
            aria-hidden="true"
            className={cn(
              "mt-0.5 shrink-0",
              TONES.info.text,
              size === "dock" ? "size-8" : "size-4",
            )}
          />
          {/* An action for the loader, before the unit itself: as large as the position at the
              bay (ER-01), a bold verb first and the measure below. */}
          <div className="grid gap-2">
            {bulkheadActions.map(({ title, detail }) => (
              <div key={title} className="tabular-nums">
                <p className={size === "dock" ? "text-2xl font-bold" : "font-semibold"}>{title}</p>
                <p className={size === "dock" ? "text-lg" : undefined}>{detail}</p>
              </div>
            ))}
          </div>
        </div>
      )}
      {matActions.length > 0 && (
        <div
          role="note"
          aria-label={t("steps.mat")}
          className={cn(
            "mb-3 flex items-start rounded-md border border-l-4 bg-surface",
            size === "dock" ? "gap-3 px-4 py-3" : "gap-2 px-3 py-2",
            matTone.border,
          )}
        >
          <Layers
            aria-hidden="true"
            className={cn("mt-0.5 shrink-0", matTone.text, size === "dock" ? "size-8" : "size-4")}
          />
          <div className="grid gap-2">
            {matActions.map(({ title, detail }, index) => (
              <div key={index} className="tabular-nums">
                <p className={size === "dock" ? "text-2xl font-bold" : "font-semibold"}>{title}</p>
                <p className={size === "dock" ? "text-lg" : undefined}>{detail}</p>
              </div>
            ))}
            <p className={look.small}>{t("steps.matCondition")}</p>
            {matProblems.map((problem) => (
              <p
                key={problem}
                className={cn(
                  TONES.danger.text,
                  size === "dock" ? "text-lg font-semibold" : "font-medium",
                )}
              >
                <CircleX
                  aria-hidden="true"
                  className={cn("mr-1 inline align-[-2px]", size === "dock" ? "size-5" : "size-4")}
                />
                <span className="sr-only">{t("steps.severity.error")}: </span>
                {problem}
              </p>
            ))}
          </div>
        </div>
      )}
      {size === "dock" && strapPlaceLine}
      {strapActions.length > 0 && (
        <div
          role="note"
          aria-label={t("steps.strap")}
          className={cn(
            "mb-3 flex items-start rounded-md border border-l-4 bg-surface",
            size === "dock" ? "gap-3 px-4 py-3" : "gap-2 px-3 py-2",
            strapTone.border,
          )}
        >
          <Link2
            aria-hidden="true"
            className={cn("mt-0.5 shrink-0", strapTone.text, size === "dock" ? "size-8" : "size-4")}
          />
          {/* A condition of the plan, once the unit is in: warning tone (danger when the check
              gives a strap no credit), shown before the details so that it is seen at the bay
              without scrolling (ER-01), then how to apply every strap (ADR-0079 section 5). */}
          <div className="grid gap-2">
            <p className={size === "dock" ? "text-2xl font-bold" : "font-semibold"}>
              {t("steps.strap")}
            </p>
            {strapActions.map(({ title, detail, stf, edges, problem }) => (
              <div key={title} className="tabular-nums">
                <p className={size === "dock" ? "text-xl font-semibold" : "font-medium"}>{title}</p>
                <p className={size === "dock" ? "text-lg" : undefined}>{detail}</p>
                {stf !== null && (
                  <p className={size === "dock" ? "text-lg font-semibold" : "font-medium"}>{stf}</p>
                )}
                {edges !== null && (
                  <p className={size === "dock" ? "text-lg font-semibold" : "font-medium"}>
                    <Shield
                      aria-hidden="true"
                      className={cn(
                        "mr-1 inline align-[-2px]",
                        strapTone.text,
                        size === "dock" ? "size-5" : "size-4",
                      )}
                    />
                    {edges}
                  </p>
                )}
                {problem !== null && (
                  <p
                    className={cn(
                      TONES.danger.text,
                      size === "dock" ? "text-lg font-semibold" : "font-medium",
                    )}
                  >
                    <CircleX
                      aria-hidden="true"
                      className={cn(
                        "mr-1 inline align-[-2px]",
                        size === "dock" ? "size-5" : "size-4",
                      )}
                    />
                    <span className="sr-only">{t("steps.severity.error")}: </span>
                    {problem}
                  </p>
                )}
              </div>
            ))}
            <ul className={cn("grid list-disc gap-1 pl-5", look.small)}>
              {STRAP_GUIDE.map((key) => (
                <li key={key}>
                  {t(
                    `steps.strapGuide.${key === "edges" && protectedStraps ? "edgesLength" : key}`,
                  )}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
      {barActions.length > 0 && (
        <div
          role="note"
          aria-label={t("steps.bar")}
          className={cn(
            "mb-3 flex items-start rounded-md border border-l-4 bg-surface",
            size === "dock" ? "gap-3 px-4 py-3" : "gap-2 px-3 py-2",
            barTone.border,
          )}
        >
          <BetweenVerticalEnd
            aria-hidden="true"
            className={cn("mt-0.5 shrink-0", barTone.text, size === "dock" ? "size-8" : "size-4")}
          />
          {/* A condition of the plan, once the unit is in: warning tone (danger when the check
              cannot use a listed bar), then where to set each bar and what it must take. */}
          <div className="grid gap-2">
            <p className={size === "dock" ? "text-2xl font-bold" : "font-semibold"}>
              {t("steps.bar")}
            </p>
            {barActions.map(({ title, detail, rail, centre, force, board, problem }) => (
              <div key={title} className="tabular-nums">
                <p className={size === "dock" ? "text-xl font-semibold" : "font-medium"}>{title}</p>
                <p className={size === "dock" ? "text-lg" : undefined}>{detail}</p>
                {rail !== null && (
                  <p className={size === "dock" ? "text-lg font-semibold" : "font-medium"}>
                    {rail}
                  </p>
                )}
                {centre !== null && (
                  <p className={size === "dock" ? "text-lg" : undefined}>{centre}</p>
                )}
                {force !== null && (
                  <p className={size === "dock" ? "text-lg font-semibold" : "font-medium"}>
                    {force}
                  </p>
                )}
                {board !== null && (
                  <p className={size === "dock" ? "text-lg" : undefined}>{board}</p>
                )}
                {problem !== null && (
                  <p
                    className={cn(
                      TONES.danger.text,
                      size === "dock" ? "text-lg font-semibold" : "font-medium",
                    )}
                  >
                    <CircleX
                      aria-hidden="true"
                      className={cn(
                        "mr-1 inline align-[-2px]",
                        size === "dock" ? "size-5" : "size-4",
                      )}
                    />
                    <span className="sr-only">{t("steps.severity.error")}: </span>
                    {problem}
                  </p>
                )}
              </div>
            ))}
            <p className={look.small}>{t("steps.barGuide")}</p>
            {barBack && (
              // A safety action for later in the round: full size on the dock (ER-01).
              <p className={size === "dock" ? "text-lg" : look.small}>{t("steps.barBack")}</p>
            )}
          </div>
        </div>
      )}
      <dl className={cn("grid", look.gap)}>
        <Entry term={t("steps.position")} termClass={look.term}>
          <span className={cn("block tabular-nums", look.position)}>{position}</span>
          <span className={cn("block", look.small)}>{t("steps.corner")}</span>
          {size !== "dock" && strapPlaceLine}
        </Entry>
        <Entry term={t("steps.orientation")} termClass={look.term}>
          {t("steps.orientationText", {
            pose: t(`steps.pose.${step.pose}`),
            along: t(`steps.along.${step.along}`),
          })}{" "}
          {/* The rotation code helps at the desk; at the bay the sentence says it. */}
          {size === "panel" && (
            <span className={cn(look.small, "tabular-nums")}>{step.rotation}</span>
          )}
        </Entry>
        <Entry term={t("steps.support")} termClass={look.term}>
          {step.onFloor
            ? t("steps.floor")
            : step.support.length === 0
              ? t("steps.nothingBelow")
              : t(step.support.length === 1 ? "steps.restsOnOne" : "steps.restsOnMany", {
                  list: list(step.support),
                })}
          {step.supportEstimated.length > 0 && (
            <span className={cn("block", look.small)}>
              {t(
                step.supportEstimated.length === 1
                  ? "steps.supportEstimatedOne"
                  : "steps.supportEstimatedMany",
                { list: list(step.supportEstimated) },
              )}
            </span>
          )}
        </Entry>
        <Entry term={t("steps.securing")} termClass={look.term}>
          <ul className="grid gap-1">
            {securing.map((text, index) => (
              <li key={index}>{text}</li>
            ))}
            {securingFindings.map(findingItem)}
            {quiet && (
              <li>
                {simulation.voidsChecked && simulation.maxGapCm !== null
                  ? t("steps.noVoid", { gap: length(simulation.maxGapCm) })
                  : t("steps.voidsUnchecked")}
              </li>
            )}
          </ul>
        </Entry>
        <Entry term={t("steps.handling")} termClass={look.term}>
          <ul className="grid gap-1">
            {/* The warning first: at the bay it must show without scrolling (ST-04, ER-01). */}
            {handlingFindings.map(findingItem)}
            {step.estimated && <li className="font-medium">{t("steps.estimated")}</li>}
            {flags.map((flag) => (
              <li key={flag}>{flag}</li>
            ))}
          </ul>
        </Entry>
      </dl>
      <div
        className={cn(
          "mt-3 border-t border-border pt-2",
          size === "dock" ? "text-base" : "text-xs",
        )}
      >
        <p className="font-medium">{t("steps.planNotes")}</p>
        <ul className="grid gap-1">
          {simulation.planNotes.map((finding) => (
            <li key={`${finding.code} ${finding.message}`}>
              <span className="font-medium">{t(`finding.${finding.code}`)}</span>
              {`: ${finding.message}`}
            </li>
          ))}
          <li className={simulation.validOnlyWithStraps ? "font-semibold" : undefined}>
            {t(simulation.validOnlyWithStraps ? "steps.strapsListed" : "steps.straps")}
          </li>
          <li>{t("steps.completed")}</li>
        </ul>
      </div>
      {/* The dock shows the decision-support notice on the page itself. */}
      {size === "panel" && (
        <p className="mt-3 border-t border-border pt-2 text-xs font-medium">{t("steps.notice")}</p>
      )}
    </section>
  );
}

function towardsKey(wall: string | null | undefined): (typeof WALLS)[number] {
  const found = WALLS.find((name) => name === wall);
  if (found === undefined) {
    throw new RangeError(`unknown wall ${String(wall)}`);
  }
  return found;
}

function Entry({
  term,
  termClass,
  children,
}: {
  term: string;
  termClass: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <dt className={termClass}>{term}</dt>
      <dd>{children}</dd>
    </div>
  );
}
