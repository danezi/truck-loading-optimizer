import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { StopMark } from "../../components/ui/stop-mark";
import { formatMass } from "../../lib/units";
import { cn } from "../../lib/utils";
import type { LeftOut, PlanLine, PlanStop } from "./model";
import { LineDetails } from "./PlanDetails";

/** Props of {@link LoadList}. */
export interface LoadListProps {
  /** The stops with their lines. */
  stops: readonly PlanStop[];
  /** What stays behind. */
  leftOut: readonly LeftOut[];
  /** Id of the selected line, or `null`. */
  selected: string | null;
  /** Called with the line the user selects, or `null` to clear the selection. */
  onSelect: (lineId: string | null) => void;
  /** Whether the details of the selected line open below it (no inspector beside the list). */
  inline?: boolean;
}

/**
 * The load list by delivery stop, and what stays behind with the reason (CA-06).
 *
 * @param props - Stops, pieces left out and the selection.
 * @returns The list.
 */
export function LoadList({ stops, leftOut, selected, onSelect, inline = false }: LoadListProps) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  return (
    <div className="space-y-5">
      {stops.map((stop) => (
        <section key={stop.number ?? "none"} aria-label={stopName(stop, t)}>
          <h3 className="flex items-center gap-3 px-2 pb-1 text-sm font-semibold">
            {stop.number !== null && <StopMark number={stop.number} />}
            <span className="min-w-0 flex-1 break-words">{stop.name ?? stopName(stop, t)}</span>
            <span className="font-normal text-muted-foreground">
              {formatMass(stop.massKg, units, language)}
            </span>
          </h3>
          <ul>
            {stop.lines.map((line) => (
              <li key={line.id}>
                <LineButton
                  line={line}
                  selected={line.id === selected}
                  onClick={() => {
                    onSelect(line.id === selected ? null : line.id);
                  }}
                />
                {inline && line.id === selected && (
                  <div className="py-3 pr-2 pl-11">
                    <LineDetails line={line} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
      {leftOut.length > 0 && (
        <section aria-labelledby="left-out" className="border-t border-border pt-4">
          <h3 id="left-out" className="px-2 pb-2 text-sm font-semibold">
            {t("list.leftOut")}
          </h3>
          <ul className="space-y-3 px-2 text-sm">
            {leftOut.map((entry) => (
              <li key={entry.key}>
                <p className="flex justify-between gap-3">
                  <span className="min-w-0 break-words">{entry.name}</span>
                  <span className="font-semibold">{entry.pieces}</span>
                </p>
                <p className="text-muted-foreground">{t(`reason.${entry.reason}`)}</p>
                {/* The engine's precise reason exists in English only. */}
                {entry.details.map((detail) => (
                  <p key={detail} lang="en" className="text-xs break-words text-muted-foreground">
                    {detail}
                  </p>
                ))}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function stopName(stop: PlanStop, t: TFunction): string {
  if (stop.number === null) {
    return t("list.noStop");
  }
  const title = t("list.stop", { stop: stop.number });
  return stop.name === null ? title : `${title}: ${stop.name}`;
}

function LineButton({
  line,
  selected,
  onClick,
}: {
  line: PlanLine;
  selected: boolean;
  onClick: () => void;
}) {
  const { t } = useTranslation();
  const counts = { loaded: line.loaded, total: line.total };
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={cn(
        "focus-ring flex min-h-11 w-full items-center justify-between gap-3 rounded-md py-2 pr-2 pl-11 text-left text-sm",
        "transition-colors duration-[var(--duration-fast)] ease-standard hover:bg-accent active:bg-accent",
        // Not colour alone: the selected line is also bold and outlined.
        selected && "bg-accent font-semibold outline outline-primary",
      )}
    >
      <span className="min-w-0 break-words">{line.name}</span>
      <span aria-hidden="true" className="shrink-0 font-semibold">
        {line.loaded === line.total ? line.loaded : t("list.partly", counts)}
      </span>
      <span className="sr-only">{t("list.pieces", counts)}</span>
    </button>
  );
}
