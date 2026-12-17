import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";

import { answered } from "../../api/problem";
import { usePreferences, useServices, useSession } from "../../app/context";
import { ArchiveButton } from "../../components/ArchiveButton";
import { LoadedContent, Page, SAVED } from "../../components/page";
import { Alert } from "../../components/ui/alert";
import { FLEET_WRITERS, may } from "../../lib/permissions";
import { FLEET_KEY, useVehicle, type StoredVehicle } from "./queries";
import { vehicleValues } from "./vehicle";
import { VehicleForm } from "./VehicleForm";

/**
 * One vehicle: read it, change it or put it into the archive (FL-01).
 *
 * @returns The page.
 */
export function VehiclePage() {
  const { vehicleId = "" } = useParams();
  const { t } = useTranslation();
  const loaded = useVehicle(vehicleId);
  if (loaded.data === undefined) {
    return (
      <Page title={t("nav.fleet")} back={{ to: "/fleet", label: t("nav.fleet") }}>
        <LoadedContent loaded={loaded}>{() => null}</LoadedContent>
      </Page>
    );
  }
  return <StoredVehicleForm key={vehicleId} stored={loaded.data} />;
}

function StoredVehicleForm({ stored }: { stored: StoredVehicle }) {
  const { t } = useTranslation();
  const { api } = useServices();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const system = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const mayWrite = useSession((s) => may(s.account, FLEET_WRITERS, stored.site_id));
  // What the form started from: a refetch in the background must not change it underneath.
  const [base] = useState(stored.vehicle);
  const params = { path: { vehicle_id: stored.id } };
  const refresh = () => queryClient.invalidateQueries({ queryKey: FLEET_KEY });
  const archive = useMutation({
    mutationFn: async () => {
      answered(await api.POST("/v1/vehicles/{vehicle_id}/archive", { params }));
      await refresh();
    },
  });
  return (
    <VehicleForm
      title={base.name}
      back={{ to: "/fleet", label: t("nav.fleet") }}
      actions={<ArchiveButton name={base.name} archive={archive} />}
      notes={
        <>
          {stored.archived && <Alert tone="info" title={t("form.archivedNote")} />}
          {!mayWrite && <Alert tone="info" title={t("form.readOnly")} />}
          {stored.catalogue_entry !== null && (
            <p className="text-sm text-muted-foreground">
              {t("vehicle.fromCatalogue", { entry: stored.catalogue_entry })}
            </p>
          )}
        </>
      }
      initial={vehicleValues(base, stored.site_id, system, language)}
      base={base}
      entry={null}
      editable={mayWrite && !stored.archived}
      save={async ({ vehicle, site }) => {
        const body = { vehicle, site_id: site };
        answered(await api.PUT("/v1/vehicles/{vehicle_id}", { params, body }));
      }}
      onSaved={async () => {
        await refresh();
        await navigate("/fleet", { state: SAVED });
      }}
    />
  );
}
