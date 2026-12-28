import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ClipboardList, Columns3, Plus, Star, Truck } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { ApiProblem } from "../../api/problem";
import { usePreferences, useServices, useSession } from "../../app/context";
import { ChoiceField, FormSection, SendProblemNote, TextField } from "../../components/form";
import { LoadedContent, Page } from "../../components/page";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { Disclosure } from "../../components/ui/disclosure";
import { EmptyState } from "../../components/ui/empty-state";
import { Progress } from "../../components/ui/progress";
import { RadioGroup } from "../../components/ui/radio-group";
import { FLEET_WRITERS, LIST_WRITERS, may, PLAN_WRITERS } from "../../lib/permissions";
import { cn } from "../../lib/utils";
import type { StoredVehicle } from "../fleet/queries";
import { useVehicles } from "../fleet/queries";
import { toggled, VehicleChecklist } from "../fleet/VehicleChecklist";
import { useLists } from "../lists/queries";
import { PLAN_NAME_MAX } from "../plan/compute";
import { StatusBadge } from "../plan/StatusBadge";
import { KEEP_TOGETHER, MAX_SPLIT_VEHICLES, type KeepTogether } from "../split/split";
import {
  bestOf,
  compareVariants,
  type Variant,
  type VariantFigures,
  type VariantsAnswer,
  type VariantsOrder,
} from "./variants";

interface ListSummary {
  id: string;
  name: string;
  units: number;
}

/**
 * Plan a stored load list in several ways and compare the variants side by side (CA-05, LO-03;
 * plan step P2.28): maximum fill and fast loading in one vehicle, and the fewest vehicles when
 * further vehicles are offered. Every variant is checked by the server and opens like any other
 * plan; the table shows the same indicators for each.
 *
 * `?list=` in the address chooses the list in advance.
 *
 * @returns The page.
 */
export function VariantsPage() {
  const { t } = useTranslation();
  const account = useSession((s) => s.account);
  const lists = useLists();
  const vehicles = useVehicles();
  return (
    <Page title={t("variants.title")} back={{ to: "/", label: t("nav.plans") }}>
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
    <VariantsForm
      lists={lists}
      vehicles={vehicles.slice(0, MAX_SPLIT_VEHICLES)}
      capped={vehicles.length > MAX_SPLIT_VEHICLES}
    />
  );
}

function VariantsForm({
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
  const [vehicleId, setVehicleId] = useState(() => vehicles[0]?.id ?? "");
  const [extra, setExtra] = useState<ReadonlySet<string>>(() => new Set());
  const [keepTogether, setKeepTogether] = useState<KeepTogether>("stop_and_group");
  const [typedName, setTypedName] = useState<string | null>(null);
  const [attempted, setAttempted] = useState(false);
  const [stoppedByUser, setStoppedByUser] = useState(false);
  const submitRef = useRef<HTMLButtonElement>(null);
  const extraId = useId();
  const list = lists.find((l) => l.id === listId) ?? lists[0];
  const name = typedName ?? list?.name ?? "";
  const trimmed = name.trim();
  const nameError =
    trimmed === ""
      ? t("newPlan.nameMissing")
      : Array.from(trimmed).length > PLAN_NAME_MAX
        ? t("newPlan.nameTooLong", { max: PLAN_NAME_MAX })
        : undefined;
  const others = vehicles.filter((v) => v.id !== vehicleId);
  const extraIds = others.filter((v) => extra.has(v.id)).map((v) => v.id);
  // The axle checks of each plan rest on the empty weight (CLAUDE.md 2.5): name the vehicles.
  const tareEstimated = vehicles
    .filter(
      (v) =>
        (v.id === vehicleId || extraIds.includes(v.id)) &&
        v.vehicle.weights.tare_source === "estimated",
    )
    .map((v) => v.vehicle.name);
  const number = new Intl.NumberFormat(language);

  const abort = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      abort.current?.abort();
    },
    [],
  );
  const compare = useMutation({
    mutationFn: (order: VariantsOrder) => {
      abort.current = new AbortController();
      return compareVariants(api, order, abort.current.signal);
    },
    // Also after a failure or a stop: the server may still have stored variant plans.
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["plans"] }),
  });
  const failure = compare.error;
  const stopped = failure !== null && stoppedByUser;

  return (
    <div className="space-y-8">
      <form
        className="space-y-6"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          setAttempted(true);
          if (nameError !== undefined) {
            const target = event.currentTarget.elements.namedItem("variants-name");
            if (target instanceof HTMLElement) {
              target.focus();
            }
            return;
          }
          if (!compare.isPending) {
            setStoppedByUser(false);
            compare.mutate({
              name: trimmed,
              listId,
              vehicleId,
              extraVehicleIds: extraIds,
              keepTogether,
            });
          }
        }}
      >
        {linkGone && <Alert tone="warning" title={t("split.linkGone")} />}
        <div
          inert={compare.isPending}
          aria-busy={compare.isPending}
          className={cn("space-y-6", compare.isPending && "opacity-60")}
        >
          <FormSection title={t("split.what")}>
            <ChoiceField
              label={t("newPlan.list")}
              hint={t("newPlan.listHint")}
              value={listId}
              onChange={(value) => {
                setListId(value);
                compare.reset();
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
              label={t("variants.name")}
              hint={t("variants.nameHint")}
              name="variants-name"
              value={name}
              onChange={(value) => {
                setTypedName(value);
                compare.reset();
              }}
              error={attempted ? nameError : undefined}
            />
          </FormSection>
          <FormSection title={t("variants.vehicles")}>
            {capped && (
              <Alert tone="info" title={t("split.vehiclesCapped", { max: MAX_SPLIT_VEHICLES })} />
            )}
            <ChoiceField
              label={t("variants.vehicle")}
              hint={t("variants.vehicleHint")}
              value={vehicleId}
              onChange={(value) => {
                setVehicleId(value);
                compare.reset();
              }}
              options={vehicles.map((stored) => ({
                value: stored.id,
                label: stored.vehicle.name,
              }))}
            />
            {others.length > 0 && (
              <div className="space-y-2">
                <p className="text-sm font-medium">{t("variants.extra")}</p>
                <p className="text-sm text-muted-foreground">{t("variants.extraHint")}</p>
                <VehicleChecklist
                  id={extraId}
                  legend={t("variants.extra")}
                  vehicles={others}
                  chosen={extra}
                  onChange={(id, checked) => {
                    compare.reset();
                    setExtra((before) => toggled(before, id, checked));
                  }}
                />
              </div>
            )}
            {tareEstimated.length > 0 && (
              <Alert
                tone="warning"
                title={t("variants.tareNamed", { vehicles: tareEstimated.join(", ") })}
              />
            )}
          </FormSection>
          {extraIds.length > 0 && (
            <FormSection title={t("split.together")}>
              <RadioGroup
                label={t("split.togetherLabel")}
                hint={t("split.togetherHint")}
                value={keepTogether}
                onValueChange={(value) => {
                  setKeepTogether(value);
                  compare.reset();
                }}
                options={KEEP_TOGETHER.map((value) => ({
                  value,
                  label: t(`split.keep.${value}`),
                }))}
              />
            </FormSection>
          )}
        </div>
        <Alert tone="info" title={t("newPlan.notice")} />
        {/* Always there, so that the start of the computation is read out. */}
        <div role="status" className="space-y-2 empty:hidden">
          {compare.isPending && (
            <>
              <Progress label={t("variants.computing")} value={null} />
              <p className="text-sm text-muted-foreground">{t("variants.wait")}</p>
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
            texts="variants.problem"
          />
        )}
        <div className="flex flex-wrap gap-3">
          <Button ref={submitRef} type="submit" loading={compare.isPending}>
            <Columns3 aria-hidden="true" />
            {t("variants.submit")}
          </Button>
          {compare.isPending && (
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
      {compare.data && <VariantsResult key={compare.submittedAt} answer={compare.data} />}
    </div>
  );
}

/** The rows of the comparison, the same for every variant, in this order. */
const ROWS = [
  "vehicles_used",
  "units_loaded",
  "mandatory_left",
  "volume_share",
  "floor_share",
  "mass_kg",
  "remaining_weight_kg",
  "remaining_volume_cm3",
  "unusable_volume_cm3",
  "axle_highest_share",
  "handling_runs",
] as const satisfies readonly (keyof VariantFigures)[];

type Row = (typeof ROWS)[number];

/** Rows with a note under their name. */
const NOTED = [
  "remaining_weight_kg",
  "remaining_volume_cm3",
  "unusable_volume_cm3",
  "axle_highest_share",
  "handling_runs",
] as const satisfies readonly Row[];

type Noted = (typeof NOTED)[number];

function noted(row: Row): row is Noted {
  return (NOTED as readonly Row[]).includes(row);
}

/**
 * The answer of a comparison: one column per variant, one row per indicator, the same rows for
 * every column (CA-05, LO-03). A refused variant shows its refusal instead of figures; the best
 * value of a row is marked with an icon and text. Every figure comes from the server.
 *
 * @param props - The answer.
 * @returns The result section.
 */
export function VariantsResult({ answer }: { answer: VariantsAnswer }) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const headingRef = useRef<HTMLHeadingElement>(null);
  // The result replaces the waiting: the focus follows it, so that it is read out.
  useEffect(() => {
    headingRef.current?.focus();
  }, []);
  const number = new Intl.NumberFormat(language, { maximumFractionDigits: 0 });
  const percent = new Intl.NumberFormat(language, { style: "percent", maximumFractionDigits: 1 });
  const cubic = new Intl.NumberFormat(language, { maximumFractionDigits: 1 });
  const variants = answer.variants;
  const shown = (figures: VariantFigures, row: Row): string => {
    switch (row) {
      case "units_loaded":
        return t("variants.of", {
          part: number.format(figures.units_loaded),
          whole: number.format(figures.units_total),
        });
      case "volume_share":
      case "floor_share":
        return percent.format(figures[row]);
      case "axle_highest_share":
        return figures.axle_highest_share === null
          ? t("variants.unknown")
          : percent.format(figures.axle_highest_share);
      case "mass_kg":
        return t("variants.kgOf", {
          part: number.format(figures.mass_kg),
          whole: number.format(figures.payload_kg),
        });
      case "remaining_weight_kg":
        return t("variants.kg", { value: number.format(figures.remaining_weight_kg) });
      case "remaining_volume_cm3":
      case "unusable_volume_cm3": {
        const value = figures[row];
        return value === null
          ? t("variants.notConfirmed")
          : t("variants.m3", { value: cubic.format(value / 1e6) });
      }
      default:
        return number.format(figures[row]);
    }
  };
  const best = new Map(ROWS.map((row) => [row, new Set(bestOf(variants, row))]));
  const cell = "px-3 py-2 align-top";
  // The indicator column stays in view while the variants scroll, with an edge to show it.
  const sticky = "sticky left-0 z-10 w-36 min-w-36 border-r border-border bg-surface sm:w-auto";
  return (
    <section aria-labelledby="variants-result" className="space-y-6">
      <h2
        id="variants-result"
        ref={headingRef}
        tabIndex={-1}
        className="text-xl font-semibold outline-none"
      >
        {t("variants.result")}
      </h2>
      <Alert tone="info" title={t("variants.compareNote")}>
        <p>{t("newPlan.notice")}</p>
      </Alert>
      {variants.length === 0 && answer.skipped.length === 0 && (
        <EmptyState icon={Columns3} title={t("variants.noneComputed")} body={t("variants.again")} />
      )}
      {variants.length > 0 && (
        // Focusable, so that a keyboard can scroll the columns on a narrow screen.
        <div
          role="region"
          aria-label={t("variants.caption")}
          tabIndex={0}
          className="focus-ring relative max-w-full overflow-x-auto rounded-lg bg-surface shadow-panel"
        >
          <table className="w-full min-w-[34rem] text-left text-sm">
            <caption className="sr-only">{t("variants.caption")}</caption>
            <thead className="border-b border-border">
              <tr>
                <th scope="col" className={cn(cell, sticky, "align-bottom")}>
                  <span className="block text-xs font-normal text-muted-foreground">
                    {t("variants.bestLegend")}
                  </span>
                </th>
                {variants.map((variant) => (
                  <th key={variant.kind} scope="col" className={cn(cell, "min-w-40")}>
                    <VariantHead variant={variant} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {ROWS.map((row) => (
                <tr key={row}>
                  <th scope="row" className={cn(cell, sticky, "font-medium text-foreground")}>
                    {t(`variants.rows.${row}`)}
                    {noted(row) && (
                      <span className="block text-xs font-normal text-muted-foreground">
                        {t(`variants.notes.${row}`)}
                      </span>
                    )}
                  </th>
                  {variants.map((variant) => (
                    <td key={variant.kind} className={cn(cell, "tabular-nums")}>
                      {variant.figures === null ? (
                        <NoFigures />
                      ) : (
                        <Value best={best.get(row)?.has(variant.kind) === true}>
                          {shown(variant.figures, row)}
                        </Value>
                      )}
                    </td>
                  ))}
                </tr>
              ))}
              <tr>
                <th scope="row" className={cn(cell, sticky, "font-medium text-foreground")}>
                  {t("variants.rows.left_over")}
                </th>
                {variants.map((variant) => (
                  <td key={variant.kind} className={cell}>
                    <LeftOver variant={variant} />
                  </td>
                ))}
              </tr>
              {/* Compare first, then open: the plans and settings come after the figures. */}
              <tr>
                <th scope="row" className={cn(cell, sticky, "font-medium text-foreground")}>
                  {t("variants.rows.open")}
                </th>
                {variants.map((variant) => (
                  <td key={variant.kind} className={cell}>
                    <VariantActions variant={variant} />
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      )}
      {variants
        .filter((v) => v.status === "refused")
        .map((variant) => (
          <Alert
            key={variant.kind}
            tone="danger"
            title={t("variants.refused", { variant: t(`variants.kinds.${variant.kind}`) })}
          >
            <p>{t("variants.refusedNext")}</p>
            <ul className="list-disc space-y-1 pl-4">
              {variant.problems.map((code) => (
                <li key={code}>
                  {t(`variants.problems.${code}`, {
                    defaultValue: t(`split.problems.${code}`, { defaultValue: code }),
                  })}
                </li>
              ))}
            </ul>
          </Alert>
        ))}
      {answer.skipped.length > 0 && (
        <section aria-labelledby="variants-skipped" className="space-y-2">
          <h3 id="variants-skipped" className="text-lg font-semibold">
            {t("variants.skippedTitle")}
          </h3>
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {answer.skipped.map((skip) => (
              <li key={skip.kind}>
                {t("variants.skippedItem", {
                  variant: t(`variants.kinds.${skip.kind}`),
                  reason: t(`variants.skipReasons.${skip.reason}`),
                })}
              </li>
            ))}
          </ul>
        </section>
      )}
    </section>
  );
}

function VariantHead({ variant }: { variant: Variant }) {
  const { t } = useTranslation();
  const label = t(`variants.kinds.${variant.kind}`);
  return (
    <div className="flex flex-col items-start gap-2 font-normal">
      <span className="text-base font-semibold text-foreground">{label}</span>
      <span className="text-xs text-muted-foreground">{t(`variants.about.${variant.kind}`)}</span>
      <StatusBadge status={variant.status} />
      {variant.same_as !== null && (
        <span className="text-xs text-muted-foreground">
          {t("variants.sameAs", { variant: t(`variants.kinds.${variant.same_as}`) })}
        </span>
      )}
    </div>
  );
}

function VariantActions({ variant }: { variant: Variant }) {
  const { t } = useTranslation();
  const label = t(`variants.kinds.${variant.kind}`);
  if (variant.plans.length === 0) {
    return <NoFigures />;
  }
  return (
    <div className="flex flex-col items-start gap-2">
      {variant.plans.length > 0 && (
        <ul className="flex flex-col gap-2">
          {variant.plans.map((plan) => (
            <li key={plan.plan_id}>
              <Button asChild variant="secondary">
                <Link to={`/plans/${encodeURIComponent(plan.plan_id)}`}>
                  {variant.plans.length === 1 ? t("split.open") : plan.vehicle_name}
                  {/* The name read out starts with the visible text (WCAG 2.5.3). */}
                  <span className="sr-only">
                    {variant.plans.length === 1 ? `: ${label}` : `: ${t("split.open")}, ${label}`}
                  </span>
                  <ArrowRight aria-hidden="true" />
                </Link>
              </Button>
            </li>
          ))}
        </ul>
      )}
      {variant.parameters.length > 0 && (
        <Disclosure summary={t("variants.parameters")}>
          {/* How the variant was computed (explainability, CLAUDE.md 2.4), as the plan records
              it: engine setting names and values. */}
          <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
            {variant.parameters.map((parameter) => (
              <div key={parameter.name} className="contents">
                <dt className="text-muted-foreground">{parameter.name}</dt>
                <dd className="font-mono break-all">{parameter.value}</dd>
              </div>
            ))}
          </dl>
        </Disclosure>
      )}
    </div>
  );
}

function NoFigures() {
  const { t } = useTranslation();
  return (
    <>
      <span aria-hidden="true" className="text-muted-foreground">
        —
      </span>
      <span className="sr-only">{t("variants.noFigures")}</span>
    </>
  );
}

function Value({ best, children }: { best: boolean; children: ReactNode }) {
  const { t } = useTranslation();
  return (
    <span className={cn("inline-flex flex-wrap items-center gap-x-2", best && "font-semibold")}>
      {children}
      {best && (
        <span className="inline-flex items-center gap-1 text-xs font-medium text-primary">
          <Star className="size-4 fill-current" aria-hidden="true" />
          {t("variants.best")}
        </span>
      )}
    </span>
  );
}

function LeftOver({ variant }: { variant: Variant }) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const number = new Intl.NumberFormat(language);
  if (variant.figures === null) {
    return <NoFigures />;
  }
  if (variant.left_over.length === 0) {
    return <span>{t("variants.nothingLeft")}</span>;
  }
  return (
    <ul className="space-y-1">
      {variant.left_over.map((item) => (
        <li key={item.line_id} className="tabular-nums">
          {t("split.pieces", { pieces: number.format(item.pieces), name: item.designation })}
          {item.priority !== "mandatory" && (
            <span className="ml-1 text-xs text-muted-foreground">{t("split.optional")}</span>
          )}
        </li>
      ))}
    </ul>
  );
}
