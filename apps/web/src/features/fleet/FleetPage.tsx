import { ChevronRight, Container, Plus } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { usePreferences, useSession } from "../../app/context";
import {
  ArchivedSwitch,
  LoadedContent,
  MoreNote,
  Page,
  RECORDS_SHOWN,
  rowContentClass,
  rowLinkClass,
  rowListClass,
} from "../../components/page";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { FLEET_WRITERS, may } from "../../lib/permissions";
import { formatMass, formatSize } from "../../lib/units";
import { useSites, useVehicles, type StoredVehicle } from "./queries";

/**
 * The fleet (FL-01).
 *
 * @returns The page.
 */
export function FleetPage() {
  const { t } = useTranslation();
  const mayWrite = useSession((s) => may(s.account, FLEET_WRITERS));
  const [archived, setArchived] = useState(false);
  const sites = useSites();
  const loaded = useVehicles(archived);
  const add = mayWrite ? (
    <Button asChild>
      <Link to="/fleet/new">
        <Plus aria-hidden="true" />
        {t("fleet.add")}
      </Link>
    </Button>
  ) : null;
  // An empty page has the button in its middle instead.
  const empty = loaded.data?.length === 0;
  return (
    <Page title={t("nav.fleet")} actions={!empty && add}>
      <ArchivedSwitch checked={archived} onChange={setArchived} />
      <LoadedContent loaded={loaded}>
        {(vehicles) =>
          vehicles.length === 0 ? (
            <EmptyState
              icon={Container}
              title={t("fleet.emptyTitle")}
              body={t("fleet.emptyBody")}
              action={add}
            />
          ) : (
            <>
              <ul className={rowListClass}>
                {vehicles.map((stored) => (
                  <li key={stored.id}>
                    <VehicleRow
                      stored={stored}
                      site={sites.data?.find(({ id }) => id === stored.site_id)?.name}
                    />
                  </li>
                ))}
              </ul>
              <MoreNote shown={vehicles.length} limit={RECORDS_SHOWN} />
            </>
          )
        }
      </LoadedContent>
    </Page>
  );
}

function VehicleRow({ stored, site }: { stored: StoredVehicle; site: string | undefined }) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const { vehicle } = stored;
  const { length_cm, width_cm, height_cm } = vehicle.interior;
  const about = [vehicle.registration, t(`vehicleKind.${vehicle.kind}`), site].filter(Boolean);
  return (
    <Link to={`/fleet/${stored.id}`} className={rowLinkClass}>
      <span className={rowContentClass}>
        <span className="min-w-0 flex-1 basis-48">
          <span className="block text-base font-medium break-words">{vehicle.name}</span>
          <span className="text-muted-foreground">{about.join(" · ")}</span>
        </span>
        <span className="text-muted-foreground">
          {formatSize([length_cm, width_cm, height_cm], units, language)}
        </span>
        <span className="text-muted-foreground">
          {t("fleet.payload", {
            payload: formatMass(vehicle.weights.payload_kg, units, language),
          })}
        </span>
        {vehicle.weights.tare_source === "estimated" && (
          <Badge tone="warning">{t("fleet.tareEstimated")}</Badge>
        )}
        {stored.archived && <Badge>{t("form.archived")}</Badge>}
      </span>
      <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-muted-foreground" />
    </Link>
  );
}
