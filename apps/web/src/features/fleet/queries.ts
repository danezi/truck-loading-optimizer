/** Vehicles, catalogue and sites from the API (FL-01, FL-08). */
import { useQuery } from "@tanstack/react-query";

import { answered, ASK_AGAIN } from "../../api/problem";
import type { components } from "../../api/schema";
import { ASK_ON_OPENING, useLoaded, useRecord } from "../../api/useLoaded";
import { useServices } from "../../app/context";
import { RECORDS_SHOWN } from "../../components/page";

/** A stored vehicle. */
export type StoredVehicle = components["schemas"]["VehicleOut"];

/** Key of everything about vehicles in the query cache. */
export const FLEET_KEY = ["fleet"] as const;

/**
 * The vehicles the user may see.
 *
 * @param archived - Whether to show the archived ones too.
 * @returns Its state (see {@link useLoaded}).
 */
export function useVehicles(archived = false) {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: [...FLEET_KEY, "list", archived],
      queryFn: async ({ signal }) => {
        const query = { limit: RECORDS_SHOWN, include_archived: archived };
        return answered(await api.GET("/v1/vehicles", { params: { query }, signal }));
      },
      ...ASK_AGAIN,
    }),
  );
}

/**
 * One vehicle, archived or not.
 *
 * @param id - Id of the vehicle.
 * @returns Its state (see {@link useLoaded}).
 */
export function useVehicle(id: string) {
  const { api } = useServices();
  return useRecord(
    useQuery({
      queryKey: [...FLEET_KEY, id],
      queryFn: async ({ signal }) => {
        const params = { path: { vehicle_id: id } };
        return answered(await api.GET("/v1/vehicles/{vehicle_id}", { params, signal }));
      },
      ...ASK_AGAIN,
      ...ASK_ON_OPENING,
    }),
    id,
  );
}

/**
 * The catalogue of vehicle models; it only changes with a new version of the server.
 *
 * @returns Its state (see {@link useLoaded}).
 */
export function useCatalogue() {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: ["catalogue"],
      queryFn: async ({ signal }) => answered(await api.GET("/v1/catalogue", { signal })),
      staleTime: Infinity,
      ...ASK_AGAIN,
    }),
  );
}

/**
 * The sites the user's roles cover.
 *
 * @returns Its state (see {@link useLoaded}).
 */
export function useSites() {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: ["sites"],
      queryFn: async ({ signal }) => {
        const query = { limit: RECORDS_SHOWN };
        return answered(await api.GET("/v1/sites", { params: { query }, signal }));
      },
      ...ASK_AGAIN,
    }),
  );
}
