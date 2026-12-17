import { useTranslation } from "react-i18next";

import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import type { Issue, IssueCode, Row } from "./list";

/** Lines named per finding; the others are marked in the list. */
const LINES_SHOWN = 5;

/** Props of {@link Findings}. */
export interface FindingsProps {
  /** The findings, blocking ones first. */
  issues: readonly Issue[];
  /** The lines, to name them. */
  rows: readonly Row[];
  /** Opens a line at the field that puts a finding right; leave it out when nothing can be changed. */
  onFix?: (lineId: string, code: Exclude<IssueCode, "stop_order_assumed">) => void;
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
  return (
    <Card
      role="region"
      aria-labelledby="findings-title"
      className="space-y-4 p-4 shadow-panel sm:p-6"
    >
      <h2 id="findings-title" className="text-lg font-semibold">
        {t("quality.title")}
      </h2>
      <ul className="divide-y divide-border">
        {codes.map((code) => {
          const found = issues.filter((issue) => issue.code === code);
          const blocking = found.some((issue) => issue.blocking);
          return (
            <li key={code} className="space-y-2 py-4 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={blocking ? "danger" : "warning"}>
                  {t(blocking ? "quality.blocking" : "quality.warning")}
                </Badge>
                <h3 className="text-sm font-medium">
                  {code === "stop_order_assumed"
                    ? t(`qualityTitle.${code}`)
                    : t("quality.lines", { title: t(`qualityTitle.${code}`), lines: found.length })}
                </h3>
              </div>
              <p className="max-w-prose text-sm text-muted-foreground">
                {t(`qualityHelp.${code}`)}
              </p>
              {code === "stop_order_assumed"
                ? onConfirmOrder && (
                    <Button variant="secondary" onClick={onConfirmOrder}>
                      {t("quality.confirmOrder")}
                    </Button>
                  )
                : onFix && (
                    <ul className="flex flex-wrap gap-2">
                      {found.slice(0, LINES_SHOWN).map(({ lineId }) => {
                        const name = names.get(lineId ?? "");
                        return lineId === null || name === undefined ? null : (
                          <li key={lineId} className="max-w-full">
                            <Button
                              variant="secondary"
                              className="max-w-full"
                              onClick={() => {
                                onFix(lineId, code);
                              }}
                            >
                              <span className="truncate">
                                {t("quality.fix", { action: t(`qualityFix.${code}`), name })}
                              </span>
                            </Button>
                          </li>
                        );
                      })}
                      {found.length > LINES_SHOWN && (
                        <li className="flex min-h-11 items-center text-sm">
                          {t("quality.more", { more: found.length - LINES_SHOWN })}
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
