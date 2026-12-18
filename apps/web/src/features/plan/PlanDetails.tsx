import type { TFunction } from "i18next";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { LoadGauge, loadLevel } from "../../components/ui/load-gauge";
import { Button } from "../../components/ui/button";
import { StopMark } from "../../components/ui/stop-mark";
import { TONES } from "../../components/ui/tone";
import {
  formatForce,
  formatLength,
  formatLoadShare,
  formatMass,
  formatShare,
  formatSize,
  formatVolume,
  type UnitSystem,
} from "../../lib/units";
import { cn } from "../../lib/utils";
import { axleName } from "./axle-name";
import {
  axleShare,
  isOutdated,
  type AxleFigure,
  type FindingGroup,
  type PlanLine,
  type PlanView,
} from "./model";
import type { UnitRow } from "./control";
import { placeText, type Capacity, type LoadingStep, type StepLoad } from "./steps";

/** Id of the heading of the findings, the target of the refusal message. */
export const FINDINGS_ID = "findings-title";

/** Props of {@link PlanDetails}. */
export interface PlanDetailsProps {
  /** The plan with its figures and findings. */
  view: PlanView;
  /** The selected line, or `null`. */
  line: PlanLine | null;
  /** The selected unit, or `null`: its details replace those of its line (CF-02). */
  unit?: UnitRow | null;
  /** Selects the unit of a step, e.g. one the selected unit rests on. */
  onSelectRank?: (rank: number) => void;
  /** Whether to ask for a selection when there is none; not beside a loading step. */
  hint?: boolean;
  /** The loading step on screen: its axle loads replace those of the full load (SI-05). */
  step?: LoadingStep | null;
  /** Mass and centre of gravity of the full load (the last step), shown without a step. */
  fullLoad?: StepLoad | null;
  /** The step's instruction card, placed after the axle loads. */
  card?: ReactNode;
}

function capacityText(capacity: Capacity, t: TFunction, language: string): string {
  if (capacity.nothingOnTop || capacity.limitN === 0) {
    return t("details.loadNothingOnTop");
  }
  if (capacity.limitN === null) {
    return t("details.loadUnknown");
  }
  // Rounded up, like the axle loads: never below the validator's figure.
  return t("details.loadShare", {
    share: formatLoadShare(capacity.loadN / capacity.limitN, language),
  });
}

/**
 * The inspector: the selected item, every axle load against its limit (RE-02) with the full load
 * or at the loading step on screen (SI-05), and the findings of the check. All figures are the
 * server's.
 *
 * @param props - The plan, the selected line and the step.
 * @returns The panel's content.
 */
export function PlanDetails(props: PlanDetailsProps) {
  const { view, line, hint = true, step = null, fullLoad = null, card = null } = props;
  const { unit = null, onSelectRank = noop } = props;
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  // What forbids the load comes before everything else about it.
  const refused = view.answer.status === "refused";
  const outdated = isOutdated(view);
  const { units_loaded: loaded } = view.answer.figures;
  const axles: (AxleFigure & { lowest_kg?: number })[] =
    step === null ? view.answer.figures.axles : step.load.axles;
  const load = step?.load ?? fullLoad;
  const length = (cm: number) => formatLength(cm, units, language);
  const { icon: DangerIcon, text: danger } = TONES.danger;
  // During loading nothing else reports a peak: the step says it in words (RE-01).
  const beyond =
    step !== null &&
    axles.some((axle) => {
      const level = loadLevel(axle.load_kg, axle.limit_kg, axle.lowest_kg);
      return level === "over" || level === "lifted";
    });
  const axlesPart = (
    <section key="axles" aria-labelledby="axles-title" className="space-y-3">
      <h3 id="axles-title" className="font-semibold">
        {step === null ? t("details.axles") : t("details.axlesAtStep", { rank: step.rank })}
      </h3>
      {beyond && (
        <p role="status" className="flex items-start gap-2 text-sm font-medium">
          <DangerIcon aria-hidden="true" className={cn("mt-0.5 size-4 shrink-0", danger)} />
          {t("details.stepBeyond")}
        </p>
      )}
      {axles.length === 0 && (
        <p className="text-sm text-muted-foreground">
          {t(loaded === 0 ? "figures.nothing" : "figures.noAxles")}
        </p>
      )}
      {axles.map((axle, index) => {
        const share = axleShare(axle);
        const mass = formatMass(Math.ceil(axle.load_kg), units, language);
        return (
          <LoadGauge
            key={index}
            compact={step !== null}
            label={axleName(axle, t, language)}
            loadKg={axle.load_kg}
            limitKg={axle.limit_kg}
            {...(axle.lowest_kg === undefined ? {} : { lowestKg: axle.lowest_kg })}
            valueText={share === null ? t("figures.unknown") : formatLoadShare(share, language)}
            detail={
              share === null || axle.limit_kg === null
                ? mass
                : t("figures.ratio", {
                    value: mass,
                    limit: formatMass(axle.limit_kg, units, language),
                  })
            }
            levelText={{
              ok: t("level.ok"),
              near: t("level.near"),
              over: t("level.over"),
              lifted: t("level.lifted"),
              unknown: t("level.unknown"),
            }}
          />
        );
      })}
      {load !== null && (
        <dl className="text-sm">
          <div className="flex flex-wrap justify-between gap-x-4 py-1">
            <dt className="text-muted-foreground">{t("details.onBoard")}</dt>
            <dd className="ml-auto tabular-nums">
              {formatMass(Math.ceil(load.massKg), units, language)}
            </dd>
          </div>
          <div className="flex flex-wrap justify-between gap-x-4 py-1">
            <dt className="text-muted-foreground">{t("details.centre")}</dt>
            <dd className="ml-auto text-right tabular-nums">
              {t("details.centreAt", {
                x: length(load.centreOfGravityCm[0]),
                y: length(load.centreOfGravityCm[1]),
                z: length(load.centreOfGravityCm[2]),
              })}
            </dd>
          </div>
          {step?.capacity && (
            <div className="flex flex-wrap justify-between gap-x-4 py-1">
              <dt className="text-muted-foreground">{t("details.loadOnIt")}</dt>
              <dd className="ml-auto text-right tabular-nums">
                {capacityText(step.capacity, t, language)}
              </dd>
            </div>
          )}
        </dl>
      )}
      {step !== null && axles.length > 0 && (
        <p className="text-xs text-muted-foreground">
          {t("details.duringLoading")}
          {view.answer.plan.tractor ? ` ${t("details.coupled")}` : ""}
        </p>
      )}
    </section>
  );
  const findingsPart = (
    <section key="findings" aria-labelledby={FINDINGS_ID} className="space-y-3">
      <h3 id={FINDINGS_ID} tabIndex={-1} className="focus-ring rounded-sm font-semibold">
        {t("details.findings")}
      </h3>
      {outdated && (
        <p className="flex items-start gap-3 text-sm font-medium">
          <DangerIcon aria-hidden="true" className={cn("mt-0.5 size-5 shrink-0", danger)} />
          {t("plan.outdated")}
        </p>
      )}
      {view.findings.length === 0 && !refused && (
        <p className="text-sm text-muted-foreground">{t("details.noFindings")}</p>
      )}
      <ul className="space-y-3">
        {view.findings.map((finding) => (
          <Finding key={`${finding.severity} ${finding.code}`} finding={finding} />
        ))}
      </ul>
    </section>
  );
  return (
    <div className="space-y-5 px-2 [&>section+section]:border-t [&>section+section]:border-border [&>section+section]:pt-5">
      {/* At a step the live axle loads come first, beside the instruction (SI-05). */}
      {card !== null && [axlesPart, <div key="card">{card}</div>]}
      {(line !== null || hint) && (
        <section aria-live="polite">
          {unit !== null ? (
            <UnitDetails row={unit} onSelectRank={onSelectRank} />
          ) : line === null ? (
            <p className="text-sm text-muted-foreground">{t("details.hint")}</p>
          ) : (
            <LineDetails line={line} />
          )}
        </section>
      )}
      {card !== null
        ? findingsPart
        : refused
          ? [findingsPart, axlesPart]
          : [axlesPart, <LeftPart key="left" view={view} />, findingsPart]}
    </div>
  );
}

function noop() {
  // Nothing to select without a handler.
}

// What is left once the load is on board (CF-06): the server's figures, confirmed by the check.
function LeftPart({ view }: { view: PlanView }) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  const found = view.answer.indicators ?? null;
  const volume = (cm3: number) => formatVolume(cm3, units, language);
  if (found === null) {
    return (
      <section aria-labelledby="left-title" className="space-y-3">
        <h3 id="left-title" className="font-semibold">
          {t("details.left")}
        </h3>
        <p className="text-sm text-muted-foreground">{t("details.leftUnchecked")}</p>
      </section>
    );
  }
  const rows: [string, string][] = [
    [
      t("details.remainingVolume"),
      t("details.remainingShare", {
        volume: volume(found.remaining_volume_cm3),
        share: formatShare(found.remaining_volume_cm3 / found.body_volume_cm3, language),
      }),
    ],
    // Rounded down: never more weight than is left.
    [
      t("details.remainingWeight"),
      formatMass(Math.floor(found.remaining_weight_kg), units, language),
    ],
    [t("details.unusable"), volume(found.unusable_volume_cm3)],
  ];
  const parts: [string, number][] = [
    [t("details.tooSmall"), found.too_small_volume_cm3],
    [t("details.inaccessible"), found.inaccessible_volume_cm3],
    [t("details.forbidden"), found.forbidden_volume_cm3],
  ];
  return (
    <section aria-labelledby="left-title" className="space-y-3">
      <h3 id="left-title" className="font-semibold">
        {t("details.left")}
      </h3>
      <dl className="text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="flex flex-wrap justify-between gap-x-4 py-1">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="ml-auto text-right tabular-nums">{value}</dd>
          </div>
        ))}
        {parts
          // Forbidden zones only where the vehicle has them.
          .filter(([label, value]) => value > 0 || label !== t("details.forbidden"))
          .map(([label, value]) => (
            <div key={label} className="flex flex-wrap justify-between gap-x-4 py-1 pl-4">
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="ml-auto text-right tabular-nums">{volume(value)}</dd>
            </div>
          ))}
      </dl>
      <p className="text-xs text-muted-foreground">
        {t("details.leftNote", { size: formatLength(found.min_usable_cm, units, language) })}
      </p>
    </section>
  );
}

/**
 * The detail card of one placed unit (CF-02): its data, what it rests on, what it carries, its
 * neighbours and the load on it against what it may take. Every relation and load is the
 * server's; the steps it names can be selected in turn.
 *
 * @param props - `row`, the unit, and `onSelectRank`, called with a step to select.
 * @returns Its heading and data.
 */
export function UnitDetails({
  row,
  onSelectRank,
}: {
  row: UnitRow;
  onSelectRank: (rank: number) => void;
}) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  const length = (cm: number) => formatLength(Math.round(cm * 10) / 10, units, language);
  const ranks = (found: number[] | null, empty: string, floor = false): ReactNode => {
    if (found === null) {
      return t("details.refusedUnknown");
    }
    if (floor) {
      return t("steps.floor");
    }
    if (found.length === 0) {
      return empty;
    }
    return (
      <span className="-mr-2 flex flex-wrap justify-end">
        {found.map((rank) => (
          <Button
            key={rank}
            variant="ghost"
            className="min-w-11 px-2 tabular-nums underline underline-offset-4"
            aria-label={t("details.selectStep", { rank })}
            onClick={() => {
              onSelectRank(rank);
            }}
          >
            {rank}
          </Button>
        ))}
      </span>
    );
  };
  const rows: [string, ReactNode][] = [
    [t("details.reference"), row.reference],
    ...(row.stop === null
      ? []
      : ([
          [
            t("details.stop"),
            row.stopName === null ? String(row.stop) : `${String(row.stop)}, ${row.stopName}`,
          ],
        ] as [string, ReactNode][])),
    [t("details.sizeLoaded"), formatSize(row.box.size, units, language)],
    [t("details.weight"), formatMass(row.massKg, units, language)],
    [t("steps.position"), placeText(row.box.origin, row.onFloor, t, length, language)],
    [
      t("steps.orientation"),
      t("steps.orientationText", {
        pose: t(`steps.pose.${row.pose}`),
        along: t(`steps.along.${row.along}`),
      }),
    ],
    [t("steps.support"), ranks(row.support, t("steps.nothingBelow"), row.onFloor)],
    [t("details.carries"), ranks(row.carries, t("details.nothing"))],
    [t("details.neighbours"), ranks(row.neighbours, t("details.none"))],
    [t("details.loadReceived"), loadText(row, t, units, language)],
  ];
  const { icon: Icon, text } = TONES.warning;
  return (
    <>
      <h3 className="flex items-start gap-2 font-semibold break-words">
        <span className="min-w-0 flex-1">
          {t("details.unitTitle", { rank: row.rank, name: row.name })}
        </span>
        {row.stop !== null && <StopMark number={row.stop} />}
      </h3>
      <dl className="mt-2 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="flex flex-wrap items-center justify-between gap-x-4 py-1.5">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="ml-auto min-w-0 text-right break-words tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      {row.capacity !== null && (
        <p className="mt-1 text-xs text-muted-foreground">{t("details.loadNote")}</p>
      )}
      {row.estimated && (
        <p className={cn("mt-2 flex items-start gap-2 text-sm font-medium", text)}>
          <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {t("details.estimated")}
        </p>
      )}
    </>
  );
}

function loadText(row: UnitRow, t: TFunction, units: UnitSystem, language: string): string {
  const { capacity } = row;
  if (capacity === null) {
    return t("details.refusedUnknown");
  }
  if (capacity.nothingOnTop || capacity.limitN === 0) {
    return t("details.loadNothingOnTop");
  }
  const load = formatForce(capacity.loadN, units, language, "up");
  if (capacity.limitN === null) {
    return `${load}, ${t("details.loadUnknown")}`;
  }
  return t("details.loadOf", {
    load,
    limit: formatForce(capacity.limitN, units, language, "down"),
    share: formatLoadShare(capacity.loadN / capacity.limitN, language),
  });
}

/**
 * Data of one line of the load list.
 *
 * @param props - `line` of the plan.
 * @returns Name and data.
 */
export function LineDetails({ line }: { line: PlanLine }) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  const rows: [string, string][] = [
    [t("details.reference"), line.reference],
    [t("details.size"), formatSize(line.sizeCm, units, language)],
    [t("details.mass"), formatMass(line.massKg, units, language)],
    [t("figures.units"), t("list.partly", { loaded: line.loaded, total: line.total })],
  ];
  if (line.ranks !== null) {
    const [first, last] = line.ranks;
    rows.push([
      t("details.order"),
      first === last ? String(first) : t("details.orderRange", { first, last }),
    ]);
  }
  if (line.stop !== null) {
    rows.push([
      t("details.stop"),
      line.stopName === null ? String(line.stop) : `${String(line.stop)}, ${line.stopName}`,
    ]);
  }
  const { icon: Icon, text } = TONES.warning;
  return (
    <>
      <h3 className="font-semibold break-words">{line.name}</h3>
      <dl className="mt-2 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="flex flex-wrap justify-between gap-x-4 py-1.5">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="ml-auto min-w-0 text-right break-words">{value}</dd>
          </div>
        ))}
      </dl>
      {line.estimated && (
        <p className={cn("mt-2 flex items-start gap-2 text-sm font-medium", text)}>
          <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {t("details.estimated")}
        </p>
      )}
    </>
  );
}

function Finding({ finding }: { finding: FindingGroup }) {
  const { t } = useTranslation();
  const { icon: Icon, text } = TONES[finding.severity === "error" ? "danger" : "warning"];
  return (
    <li className="flex items-start gap-3 text-sm">
      <Icon aria-hidden="true" className={cn("mt-0.5 size-5 shrink-0", text)} />
      <div className="min-w-0 flex-1">
        <p className="font-medium">{t(`finding.${finding.code}`)}</p>
        <details>
          <summary className="focus-ring flex min-h-11 cursor-pointer items-center rounded-sm text-muted-foreground underline underline-offset-4 hover:text-foreground">
            {t("details.more")}
          </summary>
          {/* The checker's own messages name units and limits; they exist in English only. */}
          <ul lang="en" className="space-y-2 pb-2 break-words text-muted-foreground">
            {finding.messages.map((message) => (
              <li key={message}>{message}</li>
            ))}
          </ul>
        </details>
      </div>
    </li>
  );
}
