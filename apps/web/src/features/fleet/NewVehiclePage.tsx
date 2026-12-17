import { useQueryClient } from "@tanstack/react-query";
import { Copy, PencilRuler } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router";

import { answered } from "../../api/problem";
import { usePreferences, useServices, useSession } from "../../app/context";
import { LoadedContent, Page, SAVED } from "../../components/page";
import { Alert } from "../../components/ui/alert";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { Disclosure } from "../../components/ui/disclosure";
import type { Tone } from "../../components/ui/tone";
import { FLEET_WRITERS, may } from "../../lib/permissions";
import { formatLength, formatMass } from "../../lib/units";
import { FLEET_KEY, useCatalogue } from "./queries";
import { useSupportNames } from "./useSupportNames";
import {
  catalogueCopy,
  catalogueValues,
  emptyVehicle,
  type CatalogEntry,
  type VehicleResult,
  type VehicleValues,
} from "./vehicle";
import { VehicleForm } from "./VehicleForm";

const OWN = "own";

/**
 * A new vehicle: choose a model of the catalogue or describe an own vehicle (FL-01, FL-08). The
 * choice is in the address (`?model=`), so the back button returns to the catalogue.
 *
 * @returns The page.
 */
export function NewVehiclePage() {
  const { t } = useTranslation();
  const [query] = useSearchParams();
  const model = query.get("model");
  const catalogue = useCatalogue();
  const entry = catalogue.data?.find(({ id }) => id === model) ?? null;
  if (model === OWN || entry !== null) {
    return <NewVehicle key={model} entry={entry} />;
  }
  return (
    <Page
      title={t("catalogue.title")}
      back={{ to: "/fleet", label: t("nav.fleet") }}
      actions={
        <Button asChild>
          <Link to={`/fleet/new?model=${OWN}`}>
            <PencilRuler aria-hidden="true" />
            {t("catalogue.own")}
          </Link>
        </Button>
      }
    >
      <Alert tone="info" title={t("catalogue.introTitle")}>
        {t("catalogue.introBody")}
      </Alert>
      <LoadedContent loaded={catalogue}>
        {(entries) => (
          <ul className="space-y-4">
            {entries.map((item) => (
              <li key={item.id}>
                <Model entry={item} />
              </li>
            ))}
          </ul>
        )}
      </LoadedContent>
    </Page>
  );
}

function NewVehicle({ entry }: { entry: CatalogEntry | null }) {
  const { t } = useTranslation();
  const { api } = useServices();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const names = useSupportNames();
  const system = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const account = useSession((s) => s.account);
  // Someone who may write for one site only starts with that site.
  const site = may(account, FLEET_WRITERS, null)
    ? ""
    : (account?.roles.find((grant) => FLEET_WRITERS.includes(grant.role))?.site_id ?? "");
  const save = async (result: VehicleResult, values: VehicleValues) => {
    if (entry === null) {
      const body = { vehicle: result.vehicle, site_id: result.site };
      answered(await api.POST("/v1/vehicles", { body }));
    } else {
      const body = catalogueCopy(entry, values, result);
      answered(await api.POST("/v1/vehicles/from-catalogue", { body }));
    }
  };
  return (
    <VehicleForm
      title={entry?.name ?? t("catalogue.own")}
      back={{ to: "/fleet/new", label: t("catalogue.title") }}
      initial={
        entry === null
          ? emptyVehicle(site, names)
          : catalogueValues(entry, site, names, system, language)
      }
      base={null}
      entry={entry}
      editable={may(account, FLEET_WRITERS)}
      save={save}
      onSaved={async () => {
        await queryClient.invalidateQueries({ queryKey: FLEET_KEY });
        await navigate("/fleet", { state: SAVED });
      }}
    />
  );
}

const STATUS_TONE: Readonly<Record<CatalogEntry["licence"]["status"], Tone | "neutral">> = {
  verified: "success",
  unverified: "warning",
  derived: "info",
  user: "neutral",
  missing: "neutral",
};

// A source in the catalogue is a text with its address in it.
function Source({ text }: { text: string }) {
  const address = /https:\/\/[^\s)]+/.exec(text);
  if (address === null) {
    return <>{text}</>;
  }
  const [url] = address;
  return (
    <>
      {text.slice(0, address.index)}
      <a
        href={url}
        target="_blank"
        rel="noreferrer"
        className="focus-ring -my-3 inline-flex min-h-11 items-center rounded-sm break-all underline"
      >
        {new URL(url).hostname}
      </a>
      {text.slice(address.index + url.length)}
    </>
  );
}

// On a phone the source has a line of its own below the value, never out of sight.
const valueRowClass =
  "grid grid-cols-[minmax(0,1fr)_auto_auto] items-start gap-x-4 gap-y-1 py-3 " +
  "sm:grid-cols-[10rem_6rem_7rem_minmax(0,1fr)]";

// One model with every value, its status and its source (FL-08, LO-09).
function Model({ entry }: { entry: CatalogEntry }) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const number = new Intl.NumberFormat(language, { maximumFractionDigits: 1 });
  const shown = (field: CatalogEntry["values"][number]["field"], value: number) =>
    field.endsWith("_cm")
      ? formatLength(value, units, language)
      : field.endsWith("_kg")
        ? formatMass(value, units, language)
        : field === "load_volume_m3"
          ? `${number.format(value)} m³`
          : number.format(value);
  const { licence } = entry;
  const rows = [
    ...entry.values.map(({ field, value, status, source, note }) => ({
      key: field,
      name: t(`catalogueField.${field}`),
      value: value === null || value === undefined ? "–" : shown(field, value),
      status,
      source,
      note,
    })),
    {
      key: "licence",
      name: t("catalogue.licence"),
      value: licence.category ?? "–",
      status: licence.status,
      source: licence.source,
      note: licence.note,
    },
  ];
  const unknown = rows.filter((row) => row.status === "missing").length;
  return (
    <Card className="space-y-3 p-4 shadow-panel sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h2 className="text-lg font-semibold">{entry.name}</h2>
          <p className="text-sm text-muted-foreground">
            {t(`vehicleKind.${entry.vehicle_kind}`)} · {t(`entryKind.${entry.kind}`)}
          </p>
          {entry.example_models && <p className="text-sm">{entry.example_models}</p>}
        </div>
        <Button asChild variant="secondary">
          <Link
            to={`/fleet/new?model=${encodeURIComponent(entry.id)}`}
            aria-label={t("catalogue.copyName", { name: entry.name })}
          >
            <Copy aria-hidden="true" />
            {t("catalogue.copy")}
          </Link>
        </Button>
      </div>
      <Disclosure
        summary={
          unknown === 0
            ? t("catalogue.values")
            : t("catalogue.valuesMissing", { missing: unknown, total: rows.length })
        }
      >
        {/* Roles: a table laid out as a grid is no longer one for every screen reader. */}
        <table role="table" aria-label={entry.name} className="block text-left">
          <thead role="rowgroup" className="block text-muted-foreground max-sm:sr-only">
            <tr role="row" className={valueRowClass}>
              {(["value", "number", "status", "source"] as const).map((column) => (
                <th key={column} role="columnheader" scope="col" className="font-medium">
                  {t(`catalogueColumn.${column}`)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody role="rowgroup" className="block divide-y divide-border">
            {rows.map((row) => (
              <tr key={row.key} role="row" className={valueRowClass}>
                <th role="rowheader" scope="row" className="font-normal">
                  {row.name}
                </th>
                <td role="cell" className="whitespace-nowrap">
                  {row.value}
                </td>
                <td role="cell">
                  <Badge tone={STATUS_TONE[row.status]}>{t(`valueStatus.${row.status}`)}</Badge>
                </td>
                <td
                  role="cell"
                  className="text-muted-foreground empty:hidden max-sm:col-span-full"
                  lang="en"
                >
                  {row.source && <Source text={row.source} />}
                  {row.note && <span className="block">{row.note}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Disclosure>
    </Card>
  );
}
