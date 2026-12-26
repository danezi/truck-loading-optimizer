import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Calculator, ClipboardList, Plus, Truck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router";

import { ApiProblem } from "../../api/problem";
import { usePreferences, useServices, useSession } from "../../app/context";
import { ChoiceField, FormSection, SendProblemNote, TextField } from "../../components/form";
import { LoadedContent, Page } from "../../components/page";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { Progress } from "../../components/ui/progress";
import { cn } from "../../lib/utils";
import { FLEET_WRITERS, LIST_WRITERS, may, PLAN_WRITERS } from "../../lib/permissions";
import type { StoredVehicle } from "../fleet/queries";
import { useVehicles } from "../fleet/queries";
import { useLists } from "../lists/queries";
import {
  computePlan,
  OBJECTIVES,
  PLAN_NAME_MAX,
  planName,
  type Objective,
  type PlanOrder,
} from "./compute";

interface ListSummary {
  id: string;
  name: string;
  lines: number;
  units: number;
}

/**
 * Compute a load plan from a stored load list and a fleet vehicle (CA-01, CA-04; plan step
 * P1.51). The server computes it, the independent validator checks it, and the plan opens with its
 * status: a refused plan is shown as refused, never as a loading instruction.
 *
 * `?list=` and `?vehicle=` in the address choose them in advance (from a load list's screen).
 *
 * @returns The page.
 */
export function NewPlanPage() {
  const { t } = useTranslation();
  const account = useSession((s) => s.account);
  const mayPlan = may(account, PLAN_WRITERS);
  const lists = useLists();
  const vehicles = useVehicles();
  return (
    <Page title={t("newPlan.title")} back={{ to: "/", label: t("nav.plans") }}>
      {!mayPlan ? (
        <Alert tone="info" title={t("newPlan.readOnly")} />
      ) : (
        <LoadedContent loaded={lists}>
          {(listData) => (
            <LoadedContent loaded={vehicles}>
              {(vehicleData) => (
                <Choose
                  lists={listData}
                  vehicles={vehicleData.filter(
                    // Only vehicles of sites where the user may plan: the server checks the same.
                    (stored) => !stored.archived && may(account, PLAN_WRITERS, stored.site_id),
                  )}
                />
              )}
            </LoadedContent>
          )}
        </LoadedContent>
      )}
    </Page>
  );
}

function Choose({
  lists,
  vehicles,
}: {
  lists: readonly ListSummary[];
  vehicles: readonly StoredVehicle[];
}) {
  const { t } = useTranslation();
  const mayList = useSession((s) => may(s.account, LIST_WRITERS));
  const mayFleet = useSession((s) => may(s.account, FLEET_WRITERS));
  if (lists.length === 0) {
    return (
      <EmptyState
        icon={ClipboardList}
        title={t("newPlan.noListsTitle")}
        body={t("newPlan.noListsBody")}
        {...(mayList
          ? {
              action: (
                <Button asChild>
                  <Link to="/lists/new">
                    <Plus aria-hidden="true" />
                    {t("lists.new")}
                  </Link>
                </Button>
              ),
            }
          : {})}
      />
    );
  }
  if (vehicles.length === 0) {
    return (
      <EmptyState
        icon={Truck}
        title={t("newPlan.noVehiclesTitle")}
        body={t(mayFleet ? "newPlan.noVehiclesBody" : "newPlan.noVehiclesAsk")}
        {...(mayFleet
          ? {
              action: (
                <Button asChild>
                  <Link to="/fleet/new">
                    <Plus aria-hidden="true" />
                    {t("fleet.add")}
                  </Link>
                </Button>
              ),
            }
          : {})}
      />
    );
  }
  return <PlanForm lists={lists} vehicles={vehicles} />;
}

/**
 * The entry with this id, else the first one: an id from the address may be stale.
 *
 * @param items - A list with at least one entry (the caller shows an empty state otherwise).
 * @param id - The wanted id, if any.
 * @returns The entry.
 * @throws {Error} If the list is empty.
 */
function pick<T extends { id: string }>(items: readonly T[], id: string | null): T {
  const found = items.find((item) => item.id === id) ?? items[0];
  if (found === undefined) {
    throw new Error("nothing to choose from");
  }
  return found;
}

function PlanForm({
  lists,
  vehicles,
}: {
  lists: readonly ListSummary[];
  vehicles: readonly StoredVehicle[];
}) {
  const { t } = useTranslation();
  const { api } = useServices();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const language = usePreferences((p) => p.language);
  const [address] = useSearchParams();
  const asked = { list: address.get("list"), vehicle: address.get("vehicle") };
  // A link may name a list or vehicle that is gone or not offered: never replace it silently.
  const [linkGone] = useState(
    () =>
      (asked.list !== null && !lists.some((entry) => entry.id === asked.list)) ||
      (asked.vehicle !== null && !vehicles.some((entry) => entry.id === asked.vehicle)),
  );
  const [listId, setListId] = useState(() => pick(lists, asked.list).id);
  const [vehicleId, setVehicleId] = useState(() => pick(vehicles, asked.vehicle).id);
  const [objective, setObjective] = useState<Objective>("volume");
  // The name follows the choice until the planner types one.
  const [typedName, setTypedName] = useState<string | null>(null);
  const [attempted, setAttempted] = useState(false);
  const [stoppedByUser, setStoppedByUser] = useState(false);
  const submitRef = useRef<HTMLButtonElement>(null);
  const list = pick(lists, listId);
  const vehicle = pick(vehicles, vehicleId);
  const name = typedName ?? planName(list.name, vehicle.vehicle.name);
  const trimmed = name.trim();
  const nameError =
    trimmed === ""
      ? t("newPlan.nameMissing")
      : Array.from(trimmed).length > PLAN_NAME_MAX
        ? t("newPlan.nameTooLong", { max: PLAN_NAME_MAX })
        : undefined;
  const number = new Intl.NumberFormat(language);

  const abort = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      abort.current?.abort();
    },
    [],
  );
  const compute = useMutation({
    mutationFn: (order: PlanOrder) => {
      abort.current = new AbortController();
      return computePlan(api, order, abort.current.signal);
    },
    // Also after a failure or a stop: the server may still have stored the plan.
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["plans"] }),
    onSuccess: (plan) => {
      void navigate(`/plans/${encodeURIComponent(plan.id)}`);
    },
  });
  const failure = compute.error;
  // By the user's stop, not by the error's type: a cancelled fetch rejects with whatever the
  // runtime makes of the abort.
  const stopped = failure !== null && stoppedByUser;

  return (
    <form
      className="space-y-6"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        setAttempted(true);
        if (nameError !== undefined) {
          const field = event.currentTarget.elements.namedItem("plan-name");
          if (field instanceof HTMLInputElement) {
            field.focus();
          }
          return;
        }
        if (!compute.isPending) {
          setStoppedByUser(false);
          const units = lists.find((entry) => entry.id === listId)?.units ?? Infinity;
          compute.mutate({ name: trimmed, listId, vehicleId, objective, units });
        }
      }}
    >
      {linkGone && <Alert tone="warning" title={t("newPlan.linkGone")} />}
      <div
        inert={compute.isPending}
        aria-busy={compute.isPending}
        className={cn("space-y-6", compute.isPending && "opacity-60")}
      >
        <FormSection title={t("newPlan.what")}>
          <ChoiceField
            label={t("newPlan.list")}
            hint={t("newPlan.listHint")}
            value={listId}
            onChange={setListId}
            options={lists.map((entry) => ({
              value: entry.id,
              label: t(entry.units === 1 ? "newPlan.listOptionOne" : "newPlan.listOptionMany", {
                name: entry.name,
                units: number.format(entry.units),
              }),
            }))}
          />
          <ChoiceField
            label={t("newPlan.vehicle")}
            value={vehicleId}
            onChange={setVehicleId}
            options={vehicles.map((entry) => ({ value: entry.id, label: entry.vehicle.name }))}
          />
          {vehicle.vehicle.weights.tare_source === "estimated" && (
            <Alert tone="warning" title={t("newPlan.tareEstimated")} />
          )}
          <TextField
            label={t("newPlan.name")}
            name="plan-name"
            value={name}
            onChange={setTypedName}
            error={attempted ? nameError : undefined}
          />
          <ChoiceField
            label={t("newPlan.objective")}
            hint={t("newPlan.objectiveHint")}
            value={objective}
            onChange={setObjective}
            options={OBJECTIVES.map((value) => ({
              value,
              label: t(`newPlan.objectives.${value}`),
            }))}
          />
        </FormSection>
      </div>
      <Alert tone="info" title={t("newPlan.notice")} />
      {/* Always there, so that the start of the computation is read out. */}
      <div role="status" className="space-y-2 empty:hidden">
        {compute.isPending && (
          <>
            <Progress label={t("newPlan.computing")} value={null} />
            <p className="text-sm text-muted-foreground">{t("newPlan.wait")}</p>
          </>
        )}
      </div>
      {stopped && <Alert tone="info" title={t("newPlan.stopped")} />}
      {failure !== null && !stopped && (
        <SendProblemNote
          problem={{ error: failure, rest: failure instanceof ApiProblem ? failure.details : [] }}
          texts="newPlan.problem"
        />
      )}
      <div className="flex flex-wrap gap-3">
        <Button ref={submitRef} type="submit" loading={compute.isPending}>
          <Calculator aria-hidden="true" />
          {t("newPlan.submit")}
        </Button>
        {compute.isPending && (
          <Button
            type="button"
            variant="secondary"
            onClick={() => {
              setStoppedByUser(true);
              abort.current?.abort();
              // The stop button goes away: the focus stays in the form.
              submitRef.current?.focus();
            }}
          >
            {t("newPlan.cancel")}
          </Button>
        )}
      </div>
    </form>
  );
}
