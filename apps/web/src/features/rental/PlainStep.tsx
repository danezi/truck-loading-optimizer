import { CircleCheck } from "lucide-react";
import { useId } from "react";
import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { formatLength, formatMass } from "../../lib/units";
import { cn } from "../../lib/utils";
import { placeText, type LoadingStep, type Simulation } from "../plan/steps";

/** Props of {@link PlainStep}. */
export interface PlainStepProps {
  /** The plan's steps. */
  simulation: Simulation;
  /** The step shown. */
  step: LoadingStep;
  /** Additional classes. */
  className?: string;
}

/**
 * One loading step for somebody who loads a rented van themselves (LO-06): where the thing goes,
 * how it stands, what it stands on, and what to do about it, in everyday words. The same plan as
 * the planner's step card, without the trade's terms: no measures by name, no standards, no
 * figures of the vehicle. A gap next to it always says "fill it"; nothing is ever called secured.
 *
 * @param props - Steps and the step.
 * @returns The card; screen readers hear it when the step changes.
 */
export function PlainStep({ simulation, step, className }: PlainStepProps) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const length = (cm: number) => formatLength(Math.round(cm), units, language);
  const position = placeText(step.box.origin, step.onFloor, t, length, language);
  const names = simulation.steps;
  const below = step.support.map((rank) => names[rank - 1]?.name ?? String(rank));
  const { handling } = step;
  const todo = [
    ...(step.hints.length > 0 ? [t("rental.step.fillGap")] : []),
    ...(handling.thisSideUp ? [t("rental.step.keepUpright")] : []),
    ...(handling.nothingOnTop || handling.fragility === "high"
      ? [t("rental.step.nothingOnTop")]
      : []),
    ...(handling.fragility === "high" || handling.fragility === "medium"
      ? [t("rental.step.careful")]
      : []),
    ...(step.massKg >= HEAVY_KG ? [t("rental.step.heavy")] : []),
    ...(step.estimated ? [t("rental.step.estimated")] : []),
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
        {`${heading}, ${step.name}: ${position}`}
      </p>
      <header>
        <p className="text-xl font-bold tabular-nums">{heading}</p>
        <h2 id={titleId} className="text-3xl font-bold">
          {step.name}
        </h2>
        <p className="text-base tabular-nums">
          {t("rental.step.weighs", { mass: formatMass(step.massKg, units, language) })}
        </p>
      </header>
      <dl className="grid gap-4">
        <div>
          <dt className="text-base font-semibold uppercase tracking-wide">
            {t("rental.step.where")}
          </dt>
          <dd className="text-2xl font-bold tabular-nums">{position}</dd>
        </div>
        <div>
          <dt className="text-base font-semibold uppercase tracking-wide">
            {t("rental.step.how")}
          </dt>
          <dd>{t(`rental.step.pose.${step.pose}`)}</dd>
        </div>
        <div>
          <dt className="text-base font-semibold uppercase tracking-wide">{t("rental.step.on")}</dt>
          <dd>
            {step.onFloor
              ? t("rental.step.onFloor")
              : t("rental.step.onTopOf", { list: below.join(", ") })}
          </dd>
        </div>
      </dl>
      {todo.length > 0 && (
        <ul className="grid gap-2">
          {todo.map((text) => (
            <li key={text} className="flex gap-2">
              <CircleCheck aria-hidden="true" className="mt-1 size-5 shrink-0 text-primary" />
              <span>{text}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

// From this weight a piece is carried by two people (a common rule of thumb for lifting at work).
const HEAVY_KG = 25;
