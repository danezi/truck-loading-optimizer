import type { TFunction } from "i18next";
import { X } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { LoadGauge, loadLevel } from "../../components/ui/load-gauge";
import { StopMark } from "../../components/ui/stop-mark";
import { TONES } from "../../components/ui/tone";
import {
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
import { bulkheadText } from "./PlanFigures";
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

/** Id of the heading of the selected unit, where the focus goes when a step is picked in it. */
export const UNIT_TITLE_ID = "unit-title";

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
  /** Clears the selection of the unit; without it there is no clear button. */
  onClear?: () => void;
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
  const { unit = null, onSelectRank = noop, onClear } = props;
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  // What forbids the load comes before everything else about it.
  const refused = view.answer.status === "refused";
  const outdated = isOutdated(view);
  const { units_loaded: loaded, bulkheads } = view.answer.figures;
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
      {bulkheads.length > 0 && (
        <dl className="text-sm">
          {bulkheads.map((bulkhead) => (
            <div key={bulkhead.label} className="flex flex-wrap justify-between gap-x-4 py-1">
              <dt className="break-words text-muted-foreground">
                {t("details.bulkhead", { label: bulkhead.label })}
              </dt>
              <dd className="ml-auto text-right tabular-nums">
                {bulkheadText(bulkhead, t, (kg) => formatMass(Math.ceil(kg), units, language))}
              </dd>
            </div>
          ))}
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
      {(unit !== null || line !== null || hint) && (
        <section aria-label={t("details.title")}>
          {unit !== null ? (
            <UnitDetails
              row={unit}
              refused={refused}
              onSelectRank={onSelectRank}
              {...(onClear === undefined ? {} : { onClear })}
            />
          ) : line === null ? (
            <p className="text-sm text-muted-foreground">{t("details.hint")}</p>
          ) : (
            // Only the line details are announced: a unit picked in a list is already read out.
            <div aria-live="polite">
              <LineDetails line={line} />
            </div>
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
  // Rounded down, like the weight: never more room than is left.
  const volume = (cm3: number) => formatVolume(cm3, units, language, "down");
  const { icon: WarningIcon, text: warning } = TONES.warning;
  const heading = (
    <h3 id="left-title" className="font-semibold">
      {t("details.left")}
    </h3>
  );
  if (found === null) {
    return (
      <section aria-labelledby="left-title" className="space-y-3">
        {heading}
        <p className="flex items-start gap-2 text-sm font-medium">
          <WarningIcon aria-hidden="true" className={cn("mt-0.5 size-4 shrink-0", warning)} />
          {t("details.leftUnchecked")}
        </p>
      </section>
    );
  }
  const parts: [string, number][] = [
    [t("details.tooSmall"), found.too_small_volume_cm3],
    [t("details.inaccessible"), found.inaccessible_volume_cm3],
    // Forbidden zones only where the vehicle has them.
    ...(found.forbidden_volume_cm3 > 0
      ? ([[t("details.forbidden"), found.forbidden_volume_cm3]] as [string, number][])
      : []),
  ];
  return (
    <section aria-labelledby="left-title" className="space-y-3">
      {heading}
      <dl className="text-sm">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 py-2">
          <dt className="text-muted-foreground">{t("details.remainingVolume")}</dt>
          <dd className="ml-auto text-right tabular-nums">
            <span className="block font-medium">{volume(found.remaining_volume_cm3)}</span>
            <span className="block text-xs text-muted-foreground">
              {t("details.remainingShare", {
                share: formatShare(found.remaining_volume_cm3 / found.body_volume_cm3, language),
              })}
            </span>
          </dd>
        </div>
        <div className="grid grid-cols-[1fr_auto] items-baseline gap-x-4 py-2">
          <dt className="text-muted-foreground">{t("details.remainingWeight")}</dt>
          {/* Rounded down: never more weight than is left. */}
          <dd className="text-right font-medium tabular-nums">
            {formatMass(Math.floor(found.remaining_weight_kg), units, language)}
          </dd>
          <dd className="col-span-2 mt-1 text-xs text-muted-foreground">
            {t("details.weightNote")}
          </dd>
        </div>
        <div className="flex flex-wrap justify-between gap-x-4 py-2">
          <dt className="text-muted-foreground">{t("details.unusable")}</dt>
          <dd className="ml-auto text-right tabular-nums">{volume(found.unusable_volume_cm3)}</dd>
        </div>
        {parts.map(([label, value]) => (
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

/** Props of {@link UnitDetails}. */
export interface UnitDetailsProps {
  /** The unit. */
  row: UnitRow;
  /** Whether the plan is refused: then its relations and loads are not given (CF-02). */
  refused: boolean;
  /** Called with a step to select, e.g. one the unit rests on. */
  onSelectRank: (rank: number) => void;
  /** Clears the selection; without it there is no clear button. */
  onClear?: () => void;
}

/**
 * The detail card of one placed unit (CF-02): its data, what it rests on, what it carries, its
 * neighbours and walls, and the mass resting on it against what it may carry. Every relation and
 * load is the server's; the steps it names can be selected in turn. Of a refused plan only the
 * data and the place are shown, with a notice.
 *
 * @param props - The unit, whether the plan is refused, and the handlers.
 * @returns Its heading and data.
 */
export function UnitDetails({ row, refused, onSelectRank, onClear }: UnitDetailsProps) {
  const { t, i18n } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  const length = (cm: number) => formatLength(Math.round(cm * 10) / 10, units, language);
  const { icon: WarningIcon, text: warning } = TONES.warning;
  const buttons = (found: readonly number[]) =>
    found.map((rank) => (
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
    ));
  const ranks = (found: readonly number[], empty: string, words: string[] = []): ReactNode => {
    if (found.length === 0 && words.length === 0) {
      return empty;
    }
    return (
      <span className="-mr-2 flex flex-wrap items-center justify-end gap-x-1">
        {words.length > 0 && <span className="pr-2">{words.join(", ")}</span>}
        {buttons(found)}
      </span>
    );
  };
  const mass = formatMass(row.massKg, units, language);
  const rows: [string, ReactNode, boolean?][] = [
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
    [t("details.weight"), row.estimated ? t("control.upTo", { mass }) : mass],
    [
      t("steps.position"),
      row.onFloor === null
        ? t("control.at", {
            x: length(row.box.origin[0]),
            y: length(row.box.origin[1]),
            z: length(row.box.origin[2]),
          })
        : placeText(row.box.origin, row.onFloor, t, length, language),
      true,
    ],
    [
      t("steps.orientation"),
      t("steps.orientationText", {
        pose: t(`steps.pose.${row.pose}`),
        along: t(`steps.along.${row.along}`),
      }),
      true,
    ],
  ];
  if (!refused) {
    rows.push(
      [
        t("steps.support"),
        row.onFloor === true ? t("steps.floor") : ranks(row.support ?? [], t("steps.nothingBelow")),
      ],
      [t("details.carries"), ranks(row.carries ?? [], t("details.nothing"))],
      [
        t("details.neighbours"),
        ranks(
          row.neighbours ?? [],
          t("details.none"),
          (row.walls ?? []).map((wall) =>
            t(`steps.towards.${wall as "headboard"}`).toLocaleLowerCase(i18n.language),
          ),
        ),
      ],
    );
  }
  const { capacity } = row;
  const limitKg = capacity?.limitKg ?? null;
  const level =
    capacity === null || limitKg === null || limitKg === 0
      ? null
      : loadLevel(capacity.loadKg, limitKg);
  const atLimit = level === "near" || level === "over";
  if (!refused && capacity !== null) {
    rows.push([
      t("details.loadReceived"),
      <span key="load" className="inline-flex items-start gap-2">
        {atLimit && (
          <WarningIcon aria-hidden="true" className={cn("mt-0.5 size-4 shrink-0", warning)} />
        )}
        {loadText(capacity, t, units, language)}
      </span>,
      true,
    ]);
  }
  const factor = capacity?.dynamicFactor ?? null;
  return (
    <>
      <div className="flex items-start gap-2">
        <h3
          id={UNIT_TITLE_ID}
          tabIndex={-1}
          className="focus-ring min-w-0 flex-1 rounded-sm pt-2.5 font-semibold break-words"
        >
          {t(refused ? "details.unitTitleRefused" : "details.unitTitle", {
            rank: row.rank,
            name: row.name,
          })}
        </h3>
        {row.stop !== null && (
          <span className="pt-2">
            <StopMark number={row.stop} />
          </span>
        )}
        {onClear !== undefined && (
          <Button variant="ghost" size="icon" aria-label={t("details.clear")} onClick={onClear}>
            <X aria-hidden="true" />
          </Button>
        )}
      </div>
      {refused && (
        <div className="mt-2">
          <Alert tone="warning" title={t("control.refused")} />
        </div>
      )}
      <dl className="mt-2 text-sm">
        {rows.map(([label, value, stacked = false]) =>
          stacked ? (
            // Sentences read better under their label than squeezed beside it.
            <div key={label} className="py-2">
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="mt-0.5 min-w-0 break-words tabular-nums">{value}</dd>
            </div>
          ) : (
            <div key={label} className="flex flex-wrap items-center justify-between gap-x-4 py-2">
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="ml-auto min-w-0 text-right break-words tabular-nums">{value}</dd>
            </div>
          ),
        )}
      </dl>
      {!refused && capacity !== null && factor !== null && (
        <p className="mt-1 text-xs text-muted-foreground">
          {t("details.loadNote", {
            factor: new Intl.NumberFormat(language, { maximumFractionDigits: 2 }).format(factor),
          })}
        </p>
      )}
      {row.estimated && (
        <p className={cn("mt-2 flex items-start gap-2 text-sm font-medium", warning)}>
          <WarningIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {t("details.estimated")}
        </p>
      )}
    </>
  );
}

// The static mass on a unit against what it may carry (EM-03): the load rounded up and the limit
// rounded down, so the card never looks safer than the check.
function loadText(capacity: Capacity, t: TFunction, units: UnitSystem, language: string): string {
  const load = formatMass(Math.ceil(capacity.loadKg), units, language);
  const loaded = capacity.loadKg > 0;
  if (capacity.nothingOnTop || capacity.limitKg === 0) {
    return loaded ? t("details.loadForbidden", { load }) : t("details.loadNothingOnTop");
  }
  if (capacity.limitKg === null || capacity.limitN === null) {
    return loaded ? t("details.loadUnknownWith", { load }) : t("details.loadUnknown");
  }
  return t("details.loadOf", {
    load,
    limit: formatMass(Math.floor(capacity.limitKg), units, language),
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
