import { useTranslation } from "react-i18next";

import { Checkbox } from "../../components/ui/checkbox";
import { FieldNotes } from "../../components/ui/field-notes";
import type { StoredVehicle } from "./queries";

/**
 * Fleet vehicles to tick, for the screens that offer several vehicles at once (split, plan
 * variants). A vehicle whose empty weight is estimated says so: the axle checks of its plans
 * rest on it (CLAUDE.md 2.5).
 *
 * @param props - `id` of the group (its error note is `${id}-error`), the legend read out,
 *   the vehicles in fleet order, the ticked ones, what happens on a tick and an optional error.
 * @returns The group of check boxes and its error note.
 */
export function VehicleChecklist({
  id,
  legend,
  vehicles,
  chosen,
  onChange,
  error,
}: {
  id: string;
  legend: string;
  vehicles: readonly StoredVehicle[];
  chosen: ReadonlySet<string>;
  onChange: (vehicleId: string, checked: boolean) => void;
  error?: string | undefined;
}) {
  const { t } = useTranslation();
  return (
    <>
      <fieldset
        id={id}
        aria-invalid={error !== undefined ? true : undefined}
        aria-describedby={error !== undefined ? `${id}-error` : undefined}
        className="grid gap-x-6 gap-y-1 sm:grid-cols-2"
      >
        <legend className="sr-only">{legend}</legend>
        {vehicles.map((stored) => {
          const estimated = stored.vehicle.weights.tare_source === "estimated";
          return (
            <Checkbox
              key={stored.id}
              label={stored.vehicle.name}
              hint={estimated ? t("fleet.tareEstimated") : undefined}
              caution={estimated}
              checked={chosen.has(stored.id)}
              onCheckedChange={(checked) => {
                onChange(stored.id, checked === true);
              }}
            />
          );
        })}
      </fieldset>
      <FieldNotes id={id} error={error} />
    </>
  );
}

/**
 * The set with one vehicle ticked or unticked.
 *
 * @param before - The ticked vehicles.
 * @param vehicleId - The vehicle.
 * @param checked - Whether it is ticked now.
 * @returns A new set.
 */
export function toggled(
  before: ReadonlySet<string>,
  vehicleId: string,
  checked: boolean,
): ReadonlySet<string> {
  const next = new Set(before);
  if (checked) {
    next.add(vehicleId);
  } else {
    next.delete(vehicleId);
  }
  return next;
}
