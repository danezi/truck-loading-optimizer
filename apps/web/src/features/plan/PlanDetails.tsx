import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { LoadGauge } from "../../components/ui/load-gauge";
import { TONES } from "../../components/ui/tone";
import { formatLoadShare, formatMass, formatSize } from "../../lib/units";
import { capitalised, cn } from "../../lib/utils";
import type { FindingGroup, PlanAnswer, PlanLine } from "./model";

/** Props of {@link PlanDetails}. */
export interface PlanDetailsProps {
  /** The selected line, or `null`. */
  line: PlanLine | null;
  /** The server's axle figures. */
  axles: PlanAnswer["figures"]["axles"];
  /** What the check found. */
  findings: readonly FindingGroup[];
}

/**
 * The inspector: the selected item, every axle load against its limit (RE-02) and the findings
 * of the check.
 *
 * @param props - Selected line, axles and findings.
 * @returns The panel's content.
 */
export function PlanDetails({ line, axles, findings }: PlanDetailsProps) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  return (
    <div className="space-y-5 px-2 [&>section+section]:border-t [&>section+section]:border-border [&>section+section]:pt-5">
      <section aria-live="polite">
        {line === null ? (
          <p className="text-sm text-muted-foreground">{t("details.hint")}</p>
        ) : (
          <LineDetails line={line} />
        )}
      </section>
      <section aria-labelledby="axles-title" className="space-y-4">
        <h3 id="axles-title" className="font-semibold">
          {t("details.axles")}
        </h3>
        {axles.length === 0 && (
          <p className="text-sm text-muted-foreground">{t("figures.noAxles")}</p>
        )}
        {axles.map((axle, index) => {
          const known = axle.limit_kg !== null && axle.limit_kg > 0;
          const share = known ? axle.load_kg / (axle.limit_kg ?? 1) : null;
          return (
            <LoadGauge
              key={index}
              label={
                axle.tractor
                  ? t("details.tractor", { label: axle.label })
                  : capitalised(axle.label, language)
              }
              share={share}
              valueText={share === null ? t("figures.unknown") : formatLoadShare(share, language)}
              detail={t("figures.ratio", {
                value: formatMass(Math.ceil(axle.load_kg), units, language),
                limit: known
                  ? formatMass(axle.limit_kg ?? 0, units, language)
                  : t("figures.unknown"),
              })}
              levelText={{
                ok: t("level.ok"),
                near: t("level.near"),
                over: t("level.over"),
                unknown: t("level.unknown"),
              }}
            />
          );
        })}
      </section>
      <section aria-labelledby="findings-title" className="space-y-3">
        <h3 id="findings-title" className="font-semibold">
          {t("details.findings")}
        </h3>
        {findings.length === 0 && (
          <p className="text-sm text-muted-foreground">{t("details.noFindings")}</p>
        )}
        <ul className="space-y-3">
          {findings.map((finding) => (
            <Finding key={`${finding.severity} ${finding.code}`} finding={finding} />
          ))}
        </ul>
      </section>
    </div>
  );
}

function LineDetails({ line }: { line: PlanLine }) {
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
