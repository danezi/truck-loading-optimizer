import type { TFunction } from "i18next";
import { ArrowRight, TriangleAlert } from "lucide-react";
import { useId } from "react";
import { useTranslation } from "react-i18next";

import type { components } from "../../api/schema";
import { usePreferences } from "../../app/context";
import { formatLength, formatMass } from "../../lib/units";
import { cn } from "../../lib/utils";
import { inwards } from "../plan/bars";
import {
  marginLength,
  placeText,
  strapPlaceText,
  type LoadingStep,
  type Simulation,
} from "../plan/steps";

type Violation = components["schemas"]["Violation"];
type StepHint = components["schemas"]["StepHintOut"];

/** Props of {@link PlainStep}. */
export interface PlainStepProps {
  /** The plan's steps. */
  simulation: Simulation;
  /** The step shown. */
  step: LoadingStep;
  /** Additional classes. */
  className?: string;
}

/** One line of what to do or watch at a step. */
interface Todo {
  /** The sentence. */
  text: string;
  /** A warning (danger, care) rather than an instruction. */
  warning: boolean;
}

// Findings of the check, in everyday words. Every finding the server reports is shown: a code
// without its own sentence gets the general one, never nothing (CLAUDE.md 2.1, 2.5).
const PLAIN_FINDINGS = [
  "blocking_capacity",
  "centre_of_gravity",
  "estimated_data",
  "void",
  "tipping",
  "dangerous_goods",
  "adr_review_required",
  "lashing_required",
  "anti_slip_required",
  "edge_protector_required",
  "locking_bar_required",
] as const;

/**
 * A finding of the check in everyday words (LO-06).
 *
 * @param finding - The validator's finding.
 * @param t - The translation function.
 * @returns One sentence without terms of the trade.
 */
export function plainFinding(finding: Violation, t: TFunction): string {
  const known = PLAIN_FINDINGS.find((code) => code === finding.code);
  return t(`rental.finding.${known ?? "other"}`);
}

/**
 * One loading step for somebody who loads a rented van themselves (LO-06): what to do or watch
 * first, then where the thing goes, how it stands and what it stands on, in everyday words. The
 * same plan as the planner's step card, without the trade's terms: no measures by name, no
 * standards, no figures of the vehicle. Every finding of the check is shown in plain words; a gap
 * next to it always says "fill it"; nothing is ever called secured.
 *
 * @param props - Steps and the step.
 * @returns The card; screen readers hear it when the step changes.
 */
export function PlainStep({ simulation, step, className }: PlainStepProps) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const length = (cm: number) => formatLength(Math.round(cm), units, language);
  const position = placeText(step.box.origin, step.onFloor, t, length, language, "rental.place");
  const strapPlace =
    step.strapPlacement === null
      ? null
      : // To a millimetre here: whole centimetres would use up part of the margin.
        strapPlaceText(
          step.strapPlacement,
          t,
          (cm) => formatLength(Math.round(cm * 10) / 10, units, language),
          "rental.step",
          (cm) => marginLength(cm, units, language),
        );
  const below = step.support.map((rank) =>
    t("rental.step.below", { name: simulation.steps[rank - 1]?.name ?? "", rank }),
  );
  const mass = (kg: number) => formatMass(kg, units, language);
  const todo = todos(step, simulation, t, length, mass, language);
  const notes = [
    // The plan holds only with its listed straps (ADR-0079): said for the whole load too.
    ...(simulation.validOnlyWithStraps ? [t("rental.step.strapsListed")] : []),
    ...new Set(simulation.planNotes.map((note) => plainFinding(note, t))),
  ];
  const titleId = useId();
  const heading = t("rental.step.of", { rank: step.rank, count: simulation.steps.length });
  return (
    <section
      aria-labelledby={titleId}
      // It scrolls when the text is longer than its room: the keyboard must reach it (WCAG 2.1.1).
      tabIndex={0}
      className={cn(
        "focus-ring grid max-h-full content-start gap-4 overflow-y-auto rounded-lg border-2 border-border bg-surface p-5 text-lg text-surface-foreground",
        className,
      )}
    >
      <p className="sr-only" aria-live="polite">
        {[
          `${heading}, ${step.name}: ${position}`,
          ...(strapPlace === null ? [] : [strapPlace]),
        ].join(". ")}
      </p>
      <header>
        {/* The count is in the progress bar below: the card starts with the thing itself. */}
        <h2 id={titleId} className="text-3xl font-bold">
          {step.name}
        </h2>
        <p className="text-base tabular-nums">
          {t("rental.step.weighs", { mass: formatMass(step.massKg, units, language) })}
        </p>
      </header>
      {/* What keeps people and things safe comes first: on a phone it must not be below the fold. */}
      {todo.length > 0 && (
        <ul className="grid gap-2">
          {todo.map(({ text, warning }) => (
            <li key={text} className="flex gap-2">
              {warning ? (
                <TriangleAlert aria-hidden="true" className="mt-1 size-5 shrink-0 text-warning" />
              ) : (
                <ArrowRight aria-hidden="true" className="mt-1 size-5 shrink-0 text-primary" />
              )}
              <span className={cn(warning && "font-medium")}>{text}</span>
            </li>
          ))}
        </ul>
      )}
      <dl className="grid gap-4">
        <div>
          <dt className="text-base font-semibold">{t("rental.step.where")}</dt>
          <dd className="text-2xl font-bold tabular-nums">{position}</dd>
          {/* How precisely it must stand for its straps to hold (ADR-0081), in plain words. */}
          {strapPlace !== null && (
            <dd className="mt-1 text-lg font-semibold tabular-nums">{strapPlace}</dd>
          )}
        </div>
        <div>
          <dt className="text-base font-semibold">{t("rental.step.how")}</dt>
          <dd>{t(`rental.step.pose.${step.pose}`)}</dd>
        </div>
        <div>
          <dt className="text-base font-semibold">{t("rental.step.on")}</dt>
          <dd>
            {step.onFloor
              ? t("rental.step.onFloor")
              : below.length === 0
                ? t("rental.step.nothingBelow")
                : below.join(", ")}
          </dd>
        </div>
      </dl>
      {notes.length > 0 && (
        <div className="border-t border-border pt-3 text-base">
          <p className="font-semibold">{t("rental.step.wholeLoad")}</p>
          <ul className="grid gap-1">
            {notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

// What to do or watch at this step, warnings first.
function todos(
  step: LoadingStep,
  simulation: Simulation,
  t: TFunction,
  length: (cm: number) => string,
  mass: (kg: number) => string,
  language: string,
): Todo[] {
  const { handling } = step;
  const warnings = [
    ...(handling.unNumber === null ? [] : [t("rental.step.dangerous")]),
    // A mat the plan lists under it, laid first: the plan is valid only with it (ADR-0082).
    ...step.equipment
      .filter((kind) => kind === "anti_slip_mat")
      .map(() =>
        t("rental.step.mat", {
          length: length(step.box.size[0]),
          width: length(step.box.size[1]),
        }),
      ),
    // The mat line above already says its condition: its finding is not repeated.
    ...step.findings
      .filter(
        (finding) =>
          finding.code !== "anti_slip_required" || !step.equipment.includes("anti_slip_mat"),
      )
      // The bar is said at the step after which it is set (above), never at an earlier unit.
      .filter((finding) => finding.code !== "locking_bar_required")
      .map((finding) => plainFinding(finding, t)),
    // A strap the plan lists after this step: the plan is valid only with it (ADR-0079).
    ...step.straps.flatMap((strap) => [
      t("rental.step.topStrap", { number: strap.number, distance: length(strap.xCm) }),
      // The edge protectors the plan lists under it, named by the step of each unit (ADR-0083).
      ...(strap.edgeProtectors.length === 0
        ? []
        : [
            t("rental.step.topStrapEdges", {
              number: strap.number,
              count: strap.edgeProtectors.length,
              steps: new Intl.ListFormat(language, { type: "conjunction" }).format(
                strap.edgeProtectors.map((edge) =>
                  String(
                    simulation.steps.find((other) => other.box.id === edge.unitId)?.rank ??
                      edge.unitId,
                  ),
                ),
              ),
            }),
          ]),
    ]),
    // A locking bar the plan lists after this step: the plan is valid only with it (ADR-0084).
    // Without a position read by the check, only the plain condition is said, never a guess.
    // A bar the check cannot use is never an instruction (such a plan is refused anyway).
    ...step.lockingBars.flatMap((bar) =>
      bar.problem !== null
        ? [t("rental.finding.other")]
        : bar.xCm === null
          ? [t("rental.finding.locking_bar_required")]
          : [
              t("rental.step.lockingBar", {
                number: bar.number,
                count: bar.steps.length,
                distance: length(bar.xCm),
                steps: new Intl.ListFormat(language, { type: "conjunction" }).format(
                  bar.steps.map(String),
                ),
              }),
              // Which rail, as the check read it: a bar in the wrong rail blocks nothing.
              bar.railCm !== null
                ? t("rental.step.lockingBarRail", { rail: length(bar.railCm) })
                : bar.lowCm !== null && bar.highCm !== null
                  ? t("rental.step.lockingBarBand", inwards(bar.lowCm, bar.highCm, length))
                  : t("rental.step.lockingBarHeight"),
              ...(bar.assumedCentre.length > 0 ? [t("rental.step.lockingBarHigh")] : []),
              ...(bar.spreaderBoard ? [t("rental.step.lockingBarBoard")] : []),
              // In kg, rounded up: at least the force the check computed (N / g).
              bar.forceN === null
                ? t("rental.step.lockingBarUnknown")
                : t("rental.step.lockingBarLabel", {
                    force: String(Math.ceil(bar.forceN / 10 - 1e-9)),
                    mass: mass(Math.ceil(bar.forceN / 9.80665 - 1e-9)),
                  }),
            ],
    ),
    ...(handling.fragility === "high"
      ? [t("rental.step.fragile")]
      : handling.fragility === "medium"
        ? [t("rental.step.careful")]
        : []),
    ...(step.massKg >= VERY_HEAVY_KG
      ? [t("rental.step.veryHeavy")]
      : step.massKg >= HEAVY_KG
        ? [t("rental.step.heavy")]
        : []),
    ...(step.estimated ? [t("rental.step.estimated")] : []),
    ...(step.supportEstimated.length > 0 ? [t("rental.step.belowEstimated")] : []),
  ];
  const actions = [
    ...(step.hints.length > 0
      ? step.hints.map((hint) => plainHint(hint, t, length))
      : simulation.voidsChecked
        ? []
        : [t("rental.step.gapsUnchecked")]),
    ...(handling.thisSideUp ? [t("rental.step.keepUpright")] : []),
    ...(handling.nothingOnTop || handling.fragility === "high"
      ? [t("rental.step.nothingOnTop")]
      : []),
  ];
  // One line per sentence: several findings of one kind say the same thing.
  return [
    ...[...new Set(warnings)].map((text) => ({ text, warning: true })),
    ...[...new Set(actions)].map((text) => ({ text, warning: false })),
  ];
}

// The reference mass for lifting by one person under ideal conditions (ISO 11228-1:2021, 25 kg):
// from there on the card asks for two people. Twice that is beyond two people carrying it by hand
// over stairs and ramps without strain: the card asks for a hand truck.
const HEAVY_KG = 25;
const VERY_HEAVY_KG = 50;

// What holds a thing in everyday means. A narrow gap is filled with what a removal has at hand;
// a wide one or a measure of the trade (lashing, a bar, timber) becomes a strap to the rings; a
// thing that rolls gets wedges. Wider than this, filling with boxes and blankets stops holding.
const FILL_LIMIT_CM = 30;
const STRAP_KINDS: ReadonlySet<StepHint["kind"]> = new Set([
  "lash_directly",
  "locking_bar",
  "timber_bracing",
]);

/**
 * What to do against a gap or a sliding risk the plan reports (LO-06), in everyday words.
 *
 * @param hint - The plan's hint at this step.
 * @param t - The translation function.
 * @param length - Formats a length in cm in the user's units.
 * @returns One sentence naming the side and the means: fill, strap or wedges.
 */
export function plainHint(hint: StepHint, t: TFunction, length: (cm: number) => string): string {
  if (hint.kind === "chocks") return t("rental.step.wedge");
  const words = { size: length(hint.size_cm), side: t(`rental.step.side.${hint.direction}`) };
  return STRAP_KINDS.has(hint.kind) || hint.size_cm > FILL_LIMIT_CM
    ? t("rental.step.strap", words)
    : t("rental.step.fill", words);
}
