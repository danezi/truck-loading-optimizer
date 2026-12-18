import { ListFilter } from "lucide-react";
import { useEffect, useId, useMemo, useRef, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { Select } from "../../components/ui/select";
import { StopMark } from "../../components/ui/stop-mark";
import { Switch } from "../../components/ui/switch";
import { TONES } from "../../components/ui/tone";
import { formatLength, formatMass } from "../../lib/units";
import { cn } from "../../lib/utils";
import { GOODS_TYPES } from "./colour-modes";
import {
  isFiltered,
  matches,
  NO_FILTER,
  type ControlFilter,
  type StopFilter,
  type UnitRow,
} from "./control";
import type { PlanStop } from "./model";

/** Props of {@link UnitList}. */
export interface UnitListProps {
  /** Every placed unit, in loading order. */
  rows: readonly UnitRow[];
  /** The stops of the plan. */
  stops: readonly PlanStop[];
  /** Whether the plan is refused: its places are then no loading instruction. */
  refused: boolean;
  /** The filters. */
  filter: ControlFilter;
  /** Called with other filters. */
  onFilterChange: (filter: ControlFilter) => void;
  /** The selected unit, or `null`. */
  selected: string | null;
  /** Called with the unit the user selects, or `null` to clear the selection. */
  onSelect: (unitId: string | null) => void;
  /** Details of the selected unit, shown below it when there is no inspector beside the list. */
  details?: ReactNode;
}

/**
 * The control list of the finished load (CF-01): every placed unit in loading order with its
 * position, orientation, weight and supports, and the filters by stop, by type and for fragile
 * goods (CF-03). Selecting a unit here marks it in the picture, and the reverse (CF-02).
 *
 * @param props - Units, filters and selection.
 * @returns The filters and the list.
 */
export function UnitList(props: UnitListProps) {
  const { rows, stops, refused, filter, onFilterChange, selected, onSelect } = props;
  const { details = null } = props;
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  const stopId = useId();
  const typeId = useId();
  const list = useRef<HTMLUListElement>(null);
  const shown = useMemo(() => rows.filter((row) => matches(row, filter)), [rows, filter]);
  const types = GOODS_TYPES.filter((type) => rows.some((row) => row.type === type));
  // A unit picked in the picture comes into sight in the list.
  useEffect(() => {
    const item = list.current?.querySelector(`[data-unit="${CSS.escape(selected ?? "")}"]`);
    if (item instanceof HTMLElement && typeof item.scrollIntoView === "function") {
      item.scrollIntoView({ block: "nearest" });
    }
  }, [selected]);
  const length = (cm: number) => formatLength(Math.round(cm * 10) / 10, units, language);
  const reset = (
    <Button
      variant="ghost"
      className="px-3"
      onClick={() => {
        onFilterChange(NO_FILTER);
      }}
    >
      {t("control.reset")}
    </Button>
  );
  return (
    <div className="space-y-3">
      {refused && <Alert tone="warning" title={t("control.refused")} />}
      {/* The filters and the count stay in sight while the list scrolls; they also cover the
          panel's padding (p-3) above them, so no row shows through it. */}
      <section
        aria-label={t("control.filters")}
        className="sticky -top-3 z-10 space-y-2 border-b border-border bg-surface px-2 pt-3 pb-2"
      >
        <div className="grid grid-cols-2 gap-2 text-sm">
          <div className="grid min-w-0 gap-1">
            <label htmlFor={stopId} className="font-medium">
              {t("control.stop")}
            </label>
            <Select
              id={stopId}
              value={String(filter.stop)}
              onChange={(event) => {
                onFilterChange({ ...filter, stop: stopValue(event.target.value) });
              }}
            >
              <option value="all">{t("control.allStops")}</option>
              {stops.map((stop) =>
                stop.number === null ? (
                  <option key="none" value="none">
                    {t("list.noStop")}
                  </option>
                ) : (
                  <option key={stop.number} value={String(stop.number)}>
                    {t("list.stop", { stop: stop.number })}
                    {stop.name === null ? "" : `: ${stop.name}`}
                  </option>
                ),
              )}
            </Select>
          </div>
          <div className="grid min-w-0 gap-1">
            <label htmlFor={typeId} className="font-medium">
              {t("control.type")}
            </label>
            <Select
              id={typeId}
              value={filter.type}
              onChange={(event) => {
                const type = GOODS_TYPES.find((entry) => entry === event.target.value) ?? "all";
                onFilterChange({ ...filter, type });
              }}
            >
              <option value="all">{t("control.allTypes")}</option>
              {types.map((type) => (
                <option key={type} value={type}>
                  {t(`colours.type.${type}`)}
                </option>
              ))}
            </Select>
          </div>
        </div>
        <Switch
          label={t("control.fragileOnly")}
          description={t("control.fragileNote")}
          checked={filter.fragileOnly}
          onCheckedChange={(fragileOnly) => {
            onFilterChange({ ...filter, fragileOnly });
          }}
        />
        <div className="flex min-h-11 flex-wrap items-center justify-between gap-x-3 text-sm">
          <p role="status" className="font-medium tabular-nums">
            {t(rows.length === 1 ? "control.shownOne" : "control.shownMany", {
              shown: shown.length,
              total: rows.length,
            })}
          </p>
          {isFiltered(filter) && reset}
        </div>
        <p className="text-xs text-muted-foreground">{t("control.axes")}</p>
      </section>
      {shown.length === 0 ? (
        <EmptyState
          icon={ListFilter}
          title={t("control.empty")}
          body={t("control.emptyBody")}
          action={reset}
        />
      ) : (
        <ul ref={list} aria-label={t("list.byUnit")}>
          {shown.map((row) => (
            <li key={row.id} data-unit={row.id}>
              <UnitButton
                row={row}
                refused={refused}
                selected={row.id === selected}
                mass={formatMass(row.massKg, units, language)}
                place={t("control.at", {
                  x: length(row.box.origin[0]),
                  y: length(row.box.origin[1]),
                  z: length(row.box.origin[2]),
                })}
                onClick={() => {
                  onSelect(row.id === selected ? null : row.id);
                }}
              />
              {row.id === selected && details !== null && (
                <div className="py-3 pr-2 pl-11">{details}</div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function stopValue(value: string): StopFilter {
  if (value === "all" || value === "none") {
    return value;
  }
  const number = Number(value);
  return Number.isInteger(number) ? number : NO_FILTER.stop;
}

function UnitButton({
  row,
  refused,
  selected,
  mass,
  place,
  onClick,
}: {
  row: UnitRow;
  refused: boolean;
  selected: boolean;
  mass: string;
  place: string;
  onClick: () => void;
}) {
  const { t, i18n } = useTranslation();
  const support =
    row.support === null || row.onFloor === null
      ? null
      : row.onFloor
        ? t("control.onFloor")
        : t(row.support.length === 1 ? "control.onOne" : "control.onMany", {
            list: row.support.join(", "),
          });
  const pose = t(`steps.pose.${row.pose}`).toLocaleLowerCase(i18n.language);
  // Short figures stay on one line; the sentences wrap inside the panel.
  const facts: [string, boolean][] = [
    [place, true],
    [`${pose}, ${t(`steps.along.${row.along}`)}`, false],
    ...(support === null ? [] : ([[support, false]] as [string, boolean][])),
  ];
  const { icon: Warning, text: warning } = TONES.warning;
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={cn(
        "focus-ring grid min-h-11 w-full grid-cols-[2rem_1fr_auto] items-start gap-x-3 rounded-md py-2 pr-2 text-left text-sm",
        "transition-colors duration-[var(--duration-fast)] ease-standard hover:bg-accent active:bg-accent",
        // Not colour alone: the selected unit is also bold and ringed; the ring stays when the
        // focus outline is drawn.
        selected && "bg-accent font-semibold ring-2 ring-primary ring-inset",
      )}
    >
      <span className="text-right text-muted-foreground tabular-nums">
        <span aria-hidden="true">{row.rank}</span>
        {/* Screen readers hear "Step 5, Cable drums, 22 kg, …". */}
        <span className="sr-only">
          {`${t(refused ? "control.position" : "control.step", { rank: row.rank })}, `}
        </span>
      </span>
      <span className="min-w-0 overflow-hidden">
        <span className="block break-words">{row.name}</span>
        <span className="sr-only">, </span>
        <span className="flex flex-wrap gap-x-2 text-xs font-normal text-muted-foreground tabular-nums">
          {row.estimated ? (
            <span className={cn("inline-flex items-center gap-1 whitespace-nowrap", warning)}>
              <Warning aria-hidden="true" className="size-3.5 shrink-0" />
              {t("control.upTo", { mass })}
              <span className="sr-only">{` (${t("control.estimated")})`}</span>
            </span>
          ) : (
            <span className="whitespace-nowrap">{mass}</span>
          )}
          {facts.map(([fact, short]) => (
            <span key={fact} className={short ? "whitespace-nowrap" : "min-w-0"}>
              <span aria-hidden="true">· </span>
              {fact}
            </span>
          ))}
        </span>
      </span>
      {row.stop !== null && <StopMark number={row.stop} />}
    </button>
  );
}
