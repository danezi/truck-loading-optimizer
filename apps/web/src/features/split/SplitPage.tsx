import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ClipboardList, Plus, Split, Truck } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { ApiProblem } from "../../api/problem";
import { usePreferences, useServices, useSession } from "../../app/context";
import { ChoiceField, FormSection, SendProblemNote, TextField } from "../../components/form";
import { LoadedContent, Page } from "../../components/page";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { Checkbox } from "../../components/ui/checkbox";
import { EmptyState } from "../../components/ui/empty-state";
import { FieldNotes } from "../../components/ui/field-notes";
import { Progress } from "../../components/ui/progress";
import { RadioGroup } from "../../components/ui/radio-group";
import { FLEET_WRITERS, LIST_WRITERS, may, PLAN_WRITERS } from "../../lib/permissions";
import { cn } from "../../lib/utils";
import type { StoredVehicle } from "../fleet/queries";
import { useVehicles } from "../fleet/queries";
import { useList, useLists } from "../lists/queries";
import { PLAN_NAME_MAX } from "../plan/compute";
import { PlanFigures } from "../plan/PlanFigures";
import { StatusBadge } from "../plan/StatusBadge";
import {
  KEEP_TOGETHER,
  leftOver,
  MAX_SPLIT_VEHICLES,
  splitList,
  type BlockSplit,
  type KeepTogether,
  type SplitAnswer,
  type SplitOrder,
} from "./split";

interface ListSummary {
  id: string;
  name: string;
  units: number;
}

/**
 * Split a stored load list over several fleet vehicles and compare them side by side (CA-03,
 * LO-03; plan step P2.27). The server uses as few of the chosen vehicles as it can, plans and
 * checks each one; every vehicle's plan opens like any other plan. What no vehicle takes and the
 * stops delivered by more than one vehicle are listed with the reason.
 *
 * `?list=` in the address chooses the list in advance.
 *
 * @returns The page.
 */
export function SplitPage() {
  const { t } = useTranslation();
  const account = useSession((s) => s.account);
  const lists = useLists();
  const vehicles = useVehicles();
  return (
    <Page title={t("split.title")} back={{ to: "/", label: t("nav.plans") }}>
      {!may(account, PLAN_WRITERS) ? (
        <Alert tone="info" title={t("split.readOnly")} />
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
  return (
    <SplitForm
      lists={lists}
      vehicles={vehicles.slice(0, MAX_SPLIT_VEHICLES)}
      capped={vehicles.length > MAX_SPLIT_VEHICLES}
    />
  );
}

function SplitForm({
  lists,
  vehicles,
  capped,
}: {
  lists: readonly ListSummary[];
  vehicles: readonly StoredVehicle[];
  capped: boolean;
}) {
  const { t } = useTranslation();
  const { api } = useServices();
  const queryClient = useQueryClient();
  const language = usePreferences((p) => p.language);
  const [address] = useSearchParams();
  const asked = address.get("list");
  const [linkGone] = useState(() => asked !== null && !lists.some((l) => l.id === asked));
  const [listId, setListId] = useState(
    () => (lists.find((l) => l.id === asked) ?? lists[0])?.id ?? "",
  );
  const [chosen, setChosen] = useState<ReadonlySet<string>>(
    () => new Set(vehicles.map((v) => v.id)),
  );
  const [keepTogether, setKeepTogether] = useState<KeepTogether>("stop_and_group");
  const [typedName, setTypedName] = useState<string | null>(null);
  const [attempted, setAttempted] = useState(false);
  const [stoppedByUser, setStoppedByUser] = useState(false);
  const submitRef = useRef<HTMLButtonElement>(null);
  const vehiclesId = useId();
  const list = lists.find((l) => l.id === listId) ?? lists[0];
  const name = typedName ?? list?.name ?? "";
  const trimmed = name.trim();
  const nameError =
    trimmed === ""
      ? t("newPlan.nameMissing")
      : Array.from(trimmed).length > PLAN_NAME_MAX
        ? t("newPlan.nameTooLong", { max: PLAN_NAME_MAX })
        : undefined;
  const vehicleError = chosen.size === 0 ? t("split.noVehicleChosen") : undefined;
  const tareEstimated = vehicles.some(
    (v) => chosen.has(v.id) && v.vehicle.weights.tare_source === "estimated",
  );
  const number = new Intl.NumberFormat(language);

  const abort = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      abort.current?.abort();
    },
    [],
  );
  const split = useMutation({
    mutationFn: (order: SplitOrder) => {
      abort.current = new AbortController();
      return splitList(api, order, abort.current.signal);
    },
    // Also after a failure or a stop: the server may still have stored vehicle plans.
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["plans"] }),
  });
  const failure = split.error;
  const stopped = failure !== null && stoppedByUser;

  return (
    <div className="space-y-8">
      <form
        className="space-y-6"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          setAttempted(true);
          if (nameError !== undefined || vehicleError !== undefined) {
            const target =
              nameError !== undefined
                ? event.currentTarget.elements.namedItem("split-name")
                : document.getElementById(vehiclesId)?.querySelector("button");
            if (target instanceof HTMLElement) {
              target.focus();
            }
            return;
          }
          if (!split.isPending) {
            setStoppedByUser(false);
            split.mutate({
              name: trimmed,
              listId,
              // In the order of the fleet screen: the same choice gives the same request.
              vehicleIds: vehicles.filter((v) => chosen.has(v.id)).map((v) => v.id),
              keepTogether,
            });
          }
        }}
      >
        {linkGone && <Alert tone="warning" title={t("split.linkGone")} />}
        <div
          inert={split.isPending}
          aria-busy={split.isPending}
          className={cn("space-y-6", split.isPending && "opacity-60")}
        >
          <FormSection title={t("split.what")}>
            <ChoiceField
              label={t("newPlan.list")}
              hint={t("newPlan.listHint")}
              value={listId}
              onChange={(value) => {
                setListId(value);
                split.reset();
              }}
              options={lists.map((entry) => ({
                value: entry.id,
                label: t(entry.units === 1 ? "newPlan.listOptionOne" : "newPlan.listOptionMany", {
                  name: entry.name,
                  units: number.format(entry.units),
                }),
              }))}
            />
            <TextField
              label={t("split.name")}
              hint={t("split.nameHint")}
              name="split-name"
              value={name}
              onChange={(value) => {
                setTypedName(value);
                split.reset();
              }}
              error={attempted ? nameError : undefined}
            />
          </FormSection>
          <FormSection title={t("split.vehicles")} hint={t("split.vehiclesHint")}>
            {capped && (
              <Alert tone="info" title={t("split.vehiclesCapped", { max: MAX_SPLIT_VEHICLES })} />
            )}
            <fieldset
              id={vehiclesId}
              aria-invalid={attempted && vehicleError !== undefined ? true : undefined}
              aria-describedby={
                attempted && vehicleError !== undefined ? `${vehiclesId}-error` : undefined
              }
              className="grid gap-x-6 gap-y-1 sm:grid-cols-2"
            >
              <legend className="sr-only">{t("split.vehicles")}</legend>
              {vehicles.map((stored) => {
                // The axle checks of each plan rest on the empty weight (CLAUDE.md 2.5).
                const estimated = stored.vehicle.weights.tare_source === "estimated";
                return (
                  <Checkbox
                    key={stored.id}
                    label={stored.vehicle.name}
                    hint={estimated ? t("fleet.tareEstimated") : undefined}
                    caution={estimated}
                    checked={chosen.has(stored.id)}
                    onCheckedChange={(checked) => {
                      split.reset();
                      setChosen((before) => {
                        const next = new Set(before);
                        if (checked === true) {
                          next.add(stored.id);
                        } else {
                          next.delete(stored.id);
                        }
                        return next;
                      });
                    }}
                  />
                );
              })}
            </fieldset>
            <FieldNotes id={vehiclesId} error={attempted ? vehicleError : undefined} />
            {tareEstimated && <Alert tone="warning" title={t("split.tareEstimated")} />}
          </FormSection>
          <FormSection title={t("split.together")}>
            <RadioGroup
              label={t("split.togetherLabel")}
              hint={t("split.togetherHint")}
              value={keepTogether}
              onValueChange={(value) => {
                setKeepTogether(value);
                split.reset();
              }}
              options={KEEP_TOGETHER.map((value) => ({
                value,
                label: t(`split.keep.${value}`),
              }))}
            />
          </FormSection>
        </div>
        <Alert tone="info" title={t("newPlan.notice")} />
        {/* Always there, so that the start of the computation is read out. */}
        <div role="status" className="space-y-2 empty:hidden">
          {split.isPending && (
            <>
              <Progress label={t("split.computing")} value={null} />
              <p className="text-sm text-muted-foreground">{t("split.wait")}</p>
            </>
          )}
        </div>
        {stopped && <Alert tone="info" title={t("newPlan.stopped")} />}
        {failure !== null && !stopped && (
          <SendProblemNote
            problem={{
              error: failure,
              rest: failure instanceof ApiProblem ? failure.details : [],
            }}
            texts="split.problem"
          />
        )}
        <div className="flex flex-wrap gap-3">
          <Button ref={submitRef} type="submit" loading={split.isPending}>
            <Split aria-hidden="true" />
            {t("split.submit")}
          </Button>
          {split.isPending && (
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                setStoppedByUser(true);
                abort.current?.abort();
                submitRef.current?.focus();
              }}
            >
              {t("newPlan.cancel")}
            </Button>
          )}
        </div>
      </form>
      {split.data && (
        <SplitResult
          key={split.submittedAt}
          answer={split.data}
          listId={listId}
          onChooseAgain={() => {
            document.getElementById(vehiclesId)?.querySelector("button")?.focus();
          }}
        />
      )}
    </div>
  );
}

/**
 * The answer of a split: its status, the vehicles side by side, the stops delivered twice and
 * what is left over (CA-03, LO-03). Every figure comes from the server.
 *
 * @param props - The answer, its list (for the names of the stops) and a way back to the
 *   choice of vehicles.
 * @returns The result section.
 */
export function SplitResult({
  answer,
  listId,
  onChooseAgain,
}: {
  answer: SplitAnswer;
  listId: string;
  onChooseAgain?: (() => void) | undefined;
}) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const list = useList(listId);
  const number = new Intl.NumberFormat(language);
  // The result replaces the waiting: the focus follows it, so that it is read out.
  useEffect(() => {
    headingRef.current?.focus();
  }, []);
  const stops = new Map(
    (list.data?.load_list.stops ?? []).map((stop) => [stop.id, stop.name ?? stop.id]),
  );
  const lines = new Map(
    (list.data?.load_list.lines ?? []).map((line) => [line.id, line.article.designation]),
  );
  const names = new Map(answer.vehicles.map((v) => [v.vehicle_id, v.vehicle_name]));
  const left = leftOver(answer.unassigned);
  const summary =
    answer.status === "refused"
      ? { tone: "danger" as const, title: t("split.refused") }
      : answer.status === "incomplete"
        ? {
            tone: "warning" as const,
            title:
              answer.vehicles.length === 0
                ? t("split.noVehicle")
                : answer.budget_reached
                  ? t("split.budget")
                  : answer.mandatory_unassigned === 0
                    ? t("split.incompletePlans")
                    : t(
                        answer.mandatory_unassigned === 1
                          ? "split.incompleteOne"
                          : "split.incompleteMany",
                        {
                          pieces: number.format(answer.mandatory_unassigned),
                        },
                      ),
          }
        : {
            tone: "success" as const,
            title: t(answer.vehicles.length === 1 ? "split.validatedOne" : "split.validatedMany", {
              vehicles: number.format(answer.vehicles.length),
            }),
          };
  const blockName = (block: BlockSplit) =>
    block.stop_id !== null
      ? [stops.get(block.stop_id) ?? block.stop_id, block.group].filter(Boolean).join(", ")
      : (block.group ?? lines.get(block.line_id ?? "") ?? block.line_id ?? "");
  return (
    <section aria-labelledby="split-result" className="space-y-6">
      <h2
        id="split-result"
        ref={headingRef}
        tabIndex={-1}
        className="text-xl font-semibold outline-none"
      >
        {t("split.result")}
      </h2>
      <Alert
        tone={summary.tone}
        title={summary.title}
        {...(answer.status === "incomplete" && onChooseAgain
          ? {
              action: (
                <Button type="button" variant="secondary" onClick={onChooseAgain}>
                  {t("split.chooseAgain")}
                </Button>
              ),
            }
          : {})}
      >
        <p>{t(answer.status === "refused" ? "split.refusedNext" : "newPlan.notice")}</p>
        {answer.problems.length > 0 && (
          <ul className="list-disc space-y-1 pl-4">
            {answer.problems.map((code) => (
              <li key={code}>{t(`split.problems.${code}`, { defaultValue: code })}</li>
            ))}
          </ul>
        )}
      </Alert>
      {answer.vehicles.length > 0 && (
        <ul
          className="grid gap-4 md:grid-cols-2 xl:grid-cols-3"
          aria-label={t("split.vehiclesUsed")}
        >
          {answer.vehicles.map((vehicle) => (
            <li key={vehicle.plan_id}>
              <Card className="flex h-full flex-col gap-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-lg font-semibold break-words">{vehicle.vehicle_name}</h3>
                  <StatusBadge status={vehicle.status} />
                </div>
                <PlanFigures figures={vehicle.figures} />
                <div className="mt-auto">
                  <Button asChild variant="secondary">
                    <Link to={`/plans/${encodeURIComponent(vehicle.plan_id)}`}>
                      {t("split.open")}
                      {/* The name read out starts with the visible text (WCAG 2.5.3). */}
                      <span className="sr-only">: {vehicle.vehicle_name}</span>
                      <ArrowRight aria-hidden="true" />
                    </Link>
                  </Button>
                </div>
              </Card>
            </li>
          ))}
        </ul>
      )}
      {answer.splits.length > 0 && (
        <Alert tone="warning" title={t("split.cutTitle")}>
          <p>{t("split.cutBody")}</p>
          <ul className="mt-2 list-disc space-y-1 pl-4">
            {answer.splits.map((block) => (
              <li key={`${block.stop_id ?? ""} ${block.group ?? ""} ${block.line_id ?? ""}`}>
                {t("split.cutBy", {
                  block: blockName(block),
                  vehicles: block.vehicle_ids.map((id) => names.get(id) ?? id).join(", "),
                })}
              </li>
            ))}
          </ul>
        </Alert>
      )}
      {left.length > 0 && (
        <section aria-labelledby="split-left" className="space-y-3">
          <h3 id="split-left" className="text-lg font-semibold">
            {t("split.leftTitle")}
          </h3>
          <ul className="divide-y divide-border rounded-lg border border-border">
            {left.map((entry) => (
              <li
                key={`${entry.lineId} ${entry.reason} ${entry.engineReason ?? ""}`}
                className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 p-3"
              >
                <span className="font-medium break-words tabular-nums">
                  {t("split.pieces", {
                    pieces: number.format(entry.count),
                    name: entry.designation,
                  })}
                  {!entry.mandatory && (
                    <span className="ml-2 text-sm font-normal text-muted-foreground">
                      {t("split.optional")}
                    </span>
                  )}
                </span>
                <span className="text-sm text-muted-foreground">
                  {t(`split.reasons.${entry.reason}`)}
                  {entry.engineReason !== null && ` – ${t(`reason.${entry.engineReason}`)}`}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </section>
  );
}
