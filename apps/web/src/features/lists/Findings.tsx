import { useTranslation } from "react-i18next";

import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { toneOf, type Issue, type LineIssueCode, type Row } from "./list";

/** Lines named per finding; the others follow one after the other, and are marked in the list. */
const LINES_SHOWN = 5;

/** Props of {@link Findings}. */
export interface FindingsProps {
  /** The findings, blocking ones first. */
  issues: readonly Issue[];
  /** The lines, to name them. */
  rows: readonly Row[];
  /**
   * Opens a line at the field that puts a finding right, and then the `others` with the same
   * finding; leave it out when nothing can be changed.
   */
  onFix?: (lineId: string, code: LineIssueCode, others: readonly string[]) => void;
  /** The user has looked at the order of the stops. */
  onConfirmOrder?: () => void;
}

/**
 * What is missing or suspicious in the list, before any calculation, with a way to put it right
 * (SA-05, DM-01 to DM-03).
 *
 * @param props - The findings and the fixes.
 * @returns The card, one entry per kind of finding.
 */
export function Findings({ issues, rows, onFix, onConfirmOrder }: FindingsProps) {
  const { t } = useTranslation();
  const codes = [...new Set(issues.map(({ code }) => code))];
  const names = new Map(rows.map(({ id, goods }) => [id, goods.designation]));
  const counts = (["danger", "warning", "info"] as const).flatMap((tone) => {
    const findings = issues.filter((issue) => toneOf(issue) === tone).length;
    return findings === 0 ? [] : [t(`quality.count.${tone}`, { findings })];
  });
  return (
    <Card
      role="region"
      aria-labelledby="findings-title"
      className="space-y-3 p-4 shadow-panel sm:p-6"
    >
      <div className="flex flex-wrap items-baseline gap-x-3">
        <h2 id="findings-title" className="text-lg font-semibold">
          {t("quality.title")}
        </h2>
        <p className="text-sm text-muted-foreground">{counts.join(" · ")}</p>
      </div>
      <ul className="divide-y divide-border">
        {codes.map((code) => {
          const found = issues.filter((issue) => issue.code === code);
          const tone = found[0] ? toneOf(found[0]) : "warning";
          const lines = found.flatMap(({ lineId }) => (lineId === null ? [] : [lineId]));
          return (
            <li
              key={code}
              className="grid gap-x-4 gap-y-2 py-3 last:pb-0 md:grid-cols-[8.5rem_minmax(0,1fr)_minmax(0,1fr)]"
            >
              <span>
                <Badge tone={tone}>{t(`quality.${tone}`)}</Badge>
              </span>
              <div className="space-y-1 text-sm">
                <h3 className="font-medium">
                  {code === "stop_order_assumed"
                    ? t(`qualityTitle.${code}`)
                    : t("quality.lines", { title: t(`qualityTitle.${code}`), lines: found.length })}
                </h3>
                <p className="text-muted-foreground">{t(`qualityHelp.${code}`)}</p>
              </div>
              {code === "stop_order_assumed"
                ? onConfirmOrder && (
                    <span>
                      <Button variant="secondary" onClick={onConfirmOrder}>
                        {t("quality.confirmOrder")}
                      </Button>
                    </span>
                  )
                : onFix && (
                    <ul className="flex flex-wrap gap-2">
                      {lines.slice(0, LINES_SHOWN).map((lineId) => (
                        <li key={lineId} className="max-w-full">
                          <Button
                            variant="secondary"
                            className="max-w-full"
                            onClick={() => {
                              const others = lines.filter((id) => id !== lineId);
                              onFix(lineId, code, others);
                            }}
                          >
                            <span className="truncate">
                              {t("quality.fix", {
                                action: t(`qualityFix.${code}`),
                                name: names.get(lineId) ?? lineId,
                              })}
                            </span>
                          </Button>
                        </li>
                      ))}
                      {lines.length > LINES_SHOWN && (
                        <li className="flex min-h-11 items-center text-sm">
                          {t("quality.more", { more: lines.length - LINES_SHOWN })}
                        </li>
                      )}
                    </ul>
                  )}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
