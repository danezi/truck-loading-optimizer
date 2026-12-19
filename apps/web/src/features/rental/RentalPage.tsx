import { useMutation } from "@tanstack/react-query";
import type { TFunction } from "i18next";
import { ArrowRight, ChevronRight, ClipboardList, Container, DoorOpen, Truck } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router";

import { usePreferences, useServices, useSession } from "../../app/context";
import {
  LoadedContent,
  Page,
  rowContentClass,
  rowLinkClass,
  rowListClass,
} from "../../components/page";
import { Problem } from "../../components/problem";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { Checkbox } from "../../components/ui/checkbox";
import { EmptyState } from "../../components/ui/empty-state";
import { Skeleton } from "../../components/ui/skeleton";
import { FLEET_WRITERS, may } from "../../lib/permissions";
import { formatMass, formatSize } from "../../lib/units";
import { cn } from "../../lib/utils";
import { useVehicles, type StoredVehicle } from "../fleet/queries";
import { useList, useLists } from "../lists/queries";
import {
  askRental,
  CAR_LICENCE,
  doorProblems,
  MAX_VEHICLES,
  storePlan,
  TRUCK_LICENCES,
  tripContents,
  type DoorProblem,
  type RentalAnswer,
  type RentalOption,
} from "./rental";

// 56 px, the full width of a phone; faded while it cannot be used (WCAG 1.4.1: also the hint).
const BIG_BUTTON =
  "h-14 w-full text-lg aria-disabled:cursor-not-allowed aria-disabled:opacity-50 aria-disabled:shadow-none";

/**
 * Where the step-by-step screen of a rental plan lives.
 *
 * @param planId - Id of the stored plan.
 * @returns Its address.
 */
export function rentalPlanPath(planId: string): string {
  return `/rent/plans/${encodeURIComponent(planId)}`;
}

/**
 * The rental flow for private users (LO-02, LO-04, LO-05, LO-06, ADR-0045): their list of things,
 * the vehicles they can rent, which one takes everything (or two trips in a smaller one), then the
 * loading steps of the one they choose. Plain words only: no trade terms, no figures of axles.
 * Built for a phone first; the list in the address keeps the place on a reload.
 *
 * @returns The page.
 */
export function RentalPage() {
  const { t } = useTranslation();
  const [address] = useSearchParams();
  const listId = address.get("list");
  return (
    <Page title={t("rental.title")}>
      <div className="mx-auto grid max-w-2xl gap-6">
        <p className="text-base">{t("rental.intro")}</p>
        {listId === null ? <ChooseList /> : <AskVehicles key={listId} listId={listId} />}
      </div>
    </Page>
  );
}

function Stage({ number, title }: { number: 1 | 2 | 3; title: string }) {
  const { t } = useTranslation();
  return (
    <h2 className="flex items-center gap-3 text-xl font-semibold">
      <span
        aria-hidden="true"
        className="grid size-8 shrink-0 place-items-center rounded-full bg-primary text-base font-bold text-primary-foreground tabular-nums"
      >
        {number}
      </span>
      <span>
        <span className="sr-only">{t("rental.stage", { number, count: 3 })} </span>
        {title}
      </span>
    </h2>
  );
}

function ChooseList() {
  const { t } = useTranslation();
  const lists = useLists();
  const make = (primary: boolean) => (
    <Button asChild size="lg" variant={primary ? "primary" : "secondary"}>
      <Link to="/lists/new">
        <ClipboardList aria-hidden="true" />
        {t("rental.makeList")}
      </Link>
    </Button>
  );
  return (
    <section className="grid gap-4">
      <Stage number={1} title={t("rental.listTitle")} />
      <LoadedContent loaded={lists}>
        {(found) =>
          found.length === 0 ? (
            <EmptyState
              icon={ClipboardList}
              title={t("rental.noListTitle")}
              body={t("rental.noListBody")}
              action={make(true)}
            />
          ) : (
            <>
              <ul className={rowListClass}>
                {found.map((list) => (
                  <li key={list.id}>
                    <Link to={`/rent?list=${encodeURIComponent(list.id)}`} className={rowLinkClass}>
                      <span className={rowContentClass}>
                        <span className="min-w-0 flex-1 text-base font-medium break-words">
                          {list.name}
                        </span>
                        <span className="text-muted-foreground">
                          {t("rental.things", { count: list.units })}
                        </span>
                      </span>
                      <ChevronRight
                        aria-hidden="true"
                        className="size-5 shrink-0 text-muted-foreground"
                      />
                    </Link>
                  </li>
                ))}
              </ul>
              <div>{make(false)}</div>
            </>
          )
        }
      </LoadedContent>
    </section>
  );
}

function AskVehicles({ listId }: { listId: string }) {
  const { t } = useTranslation();
  const { api } = useServices();
  const list = useList(listId);
  const vehicles = useVehicles();
  const mayAddVehicle = useSession((session) => may(session.account, FLEET_WRITERS));
  // Every vehicle is asked about unless the user leaves it out.
  const [left, setLeft] = useState<ReadonlySet<string>>(new Set());
  const [truck, setTruck] = useState(false);
  const abort = useAbort();
  const ask = useMutation({
    mutationFn: (vehicleIds: string[]) =>
      askRental(
        api,
        { listId, vehicleIds, licences: truck ? TRUCK_LICENCES : CAR_LICENCE },
        abort.current.signal,
      ),
  });
  const listName = list.data?.load_list.name ?? "";
  const asked = (vehicles.data ?? [])
    .filter((v) => !left.has(v.id))
    .slice(0, MAX_VEHICLES)
    .map((v) => v.id);
  const hintId = useId();
  // On a phone the answer comes below the fold: it is brought into view and focused once it is in.
  const answerRef = useRef<HTMLElement>(null);
  const answered = ask.data !== undefined || ask.error !== null;
  useEffect(() => {
    if (answered) {
      answerRef.current?.focus();
    }
  }, [answered]);
  return (
    <>
      <section className="grid gap-3">
        <Stage number={1} title={t("rental.listTitle")} />
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-surface p-4">
          <p className="min-w-0 text-base font-medium break-words">
            {list.data === undefined ? <Skeleton className="h-5 w-40" /> : listName}
          </p>
          <Button asChild variant="secondary" size="lg">
            <Link to="/rent">{t("rental.changeList")}</Link>
          </Button>
        </div>
        {list.error !== null && list.data === undefined && (
          <Problem error={list.error} onRetry={list.retry} retrying={list.retrying} />
        )}
      </section>
      <section className="grid gap-4">
        <Stage number={2} title={t("rental.vehiclesTitle")} />
        <LoadedContent loaded={vehicles}>
          {(found) =>
            found.length === 0 ? (
              <EmptyState
                icon={Container}
                title={t("rental.noVehiclesTitle")}
                body={t("rental.noVehiclesBody")}
                action={
                  mayAddVehicle ? (
                    <Button asChild size="lg">
                      <Link to="/fleet/new">{t("rental.addVehicle")}</Link>
                    </Button>
                  ) : null
                }
              />
            ) : (
              <form
                className="grid gap-4"
                onSubmit={(event) => {
                  event.preventDefault();
                  if (asked.length > 0 && !ask.isPending) {
                    ask.mutate(asked);
                  }
                }}
              >
                <fieldset className="grid gap-1 rounded-lg border border-border bg-surface p-4">
                  <legend className="px-1 text-base font-medium">
                    {t("rental.whichVehicles")}
                  </legend>
                  {found.map((vehicle) => (
                    <VehicleChoice
                      key={vehicle.id}
                      vehicle={vehicle}
                      checked={!left.has(vehicle.id)}
                      onChange={(checked) => {
                        ask.reset();
                        setLeft((before) => {
                          const after = new Set(before);
                          if (checked) {
                            after.delete(vehicle.id);
                          } else {
                            after.add(vehicle.id);
                          }
                          return after;
                        });
                      }}
                    />
                  ))}
                  {found.length > MAX_VEHICLES && (
                    <p className="text-sm">{t("rental.tooMany", { count: MAX_VEHICLES })}</p>
                  )}
                </fieldset>
                <div className="rounded-lg border border-border bg-surface p-4">
                  <Checkbox
                    label={t("rental.truckLicence")}
                    hint={t("rental.truckLicenceHint")}
                    checked={truck}
                    onCheckedChange={(value) => {
                      ask.reset();
                      setTruck(value === true);
                    }}
                  />
                </div>
                <Button
                  type="submit"
                  size="lg"
                  className={BIG_BUTTON}
                  loading={ask.isPending}
                  aria-disabled={asked.length === 0 ? true : undefined}
                  aria-describedby={asked.length === 0 ? hintId : undefined}
                >
                  {ask.isPending ? t("rental.asking") : t("rental.ask")}
                  <ArrowRight aria-hidden="true" />
                </Button>
                <p id={hintId} role="status" className="text-sm empty:hidden">
                  {asked.length === 0 ? t("rental.chooseOne") : ""}
                </p>
              </form>
            )
          }
        </LoadedContent>
      </section>
      {(ask.isPending || ask.data !== undefined || ask.error !== null) && (
        <section
          ref={answerRef}
          tabIndex={-1}
          aria-busy={ask.isPending}
          className="grid scroll-mt-4 gap-4 outline-none"
        >
          <Stage number={3} title={t("rental.resultTitle")} />
          {ask.isPending ? (
            <div role="status" className="grid gap-3">
              <p>{t("rental.asking")}</p>
              <Skeleton className="h-40 w-full rounded-lg" />
            </div>
          ) : ask.error !== null ? (
            <Problem
              error={ask.error}
              onRetry={() => {
                ask.mutate(asked);
              }}
              retrying={false}
            />
          ) : (
            <Result
              answer={ask.data}
              listId={listId}
              listName={listName}
              lines={list.data?.load_list.lines ?? []}
              vehicles={vehicles.data ?? []}
            />
          )}
        </section>
      )}
    </>
  );
}

function VehicleChoice({
  vehicle,
  checked,
  onChange,
}: {
  vehicle: StoredVehicle;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const { interior, weights } = vehicle.vehicle;
  return (
    <Checkbox
      label={vehicle.vehicle.name}
      hint={t("rental.vehicleFacts", {
        size: formatSize(
          [interior.length_cm, interior.width_cm, interior.height_cm],
          units,
          language,
        ),
        mass: formatMass(weights.payload_kg, units, language),
      }).replace(/(\d) (cm|kg|in|lb)/g, "$1\u00a0$2")}
      checked={checked}
      onCheckedChange={(value) => {
        onChange(value === true);
      }}
    />
  );
}

// Replaced on mount; a request is only sent after it.
const UNUSED = new AbortController();

// A request still running when the page is left is cancelled.
function useAbort() {
  const abort = useRef<AbortController>(UNUSED);
  useEffect(() => {
    const controller = new AbortController();
    abort.current = controller;
    return () => {
      controller.abort();
    };
  }, []);
  return abort;
}

function Result({
  answer,
  listId,
  listName,
  lines,
  vehicles,
}: {
  answer: RentalAnswer;
  listId: string;
  listName: string;
  lines: readonly { id: string; article: { designation: string } }[];
  vehicles: readonly StoredVehicle[];
}) {
  const { t } = useTranslation();
  const nameOf = useMemo(() => {
    const names = new Map(vehicles.map((v) => [v.id, v.vehicle.name]));
    return (id: string) => names.get(id) ?? t("rental.unknownVehicle");
  }, [vehicles, t]);
  const things = useMemo(
    () => new Map(lines.map((line) => [line.id, line.article.designation])),
    [lines],
  );
  const { recommended, drivable, two_trips: twoTrips } = answer;
  const doors = doorProblems(answer.door_checks, things);
  const shown = new Set(
    [recommended, drivable, twoTrips].flatMap((option) => (option ? [option.vehicle_id] : [])),
  );
  const elsewhere = doors.filter((problem) => !shown.has(problem.vehicleId));
  const doorsOf = (vehicleId: string) => doors.filter((problem) => problem.vehicleId === vehicleId);
  // LO-05: an option the user may drive comes first; a vehicle their licence may not cover stays
  // in the answer, below, and never carries the main button.
  const options = [
    ...(recommended === null
      ? []
      : [{ key: "recommended", title: t("rental.recommended"), option: recommended, steps: true }]),
    ...(drivable === null || drivable.vehicle_id === recommended?.vehicle_id
      ? []
      : [{ key: "drivable", title: t("rental.drivable"), option: drivable, steps: true }]),
    ...(twoTrips === null
      ? []
      : [{ key: "twoTrips", title: t("rental.twoTrips"), option: twoTrips, steps: false }]),
  ];
  const cards = [
    ...options.filter((card) => !card.option.licence_warning),
    ...options.filter((card) => card.option.licence_warning),
  ];
  return (
    <div className="grid gap-4">
      {recommended === null && twoTrips === null && (
        <Alert tone="danger" title={t("rental.nothingFits")}>
          {t("rental.nothingFitsBody")}
        </Alert>
      )}
      {cards.map(({ key, title, option, steps }, index) => (
        <OptionCard
          key={key}
          title={title}
          option={option}
          vehicle={nameOf(option.vehicle_id)}
          plan={steps ? { listId, name: `${listName} · ${nameOf(option.vehicle_id)}` } : null}
          main={index === 0}
          doors={doorsOf(option.vehicle_id)}
        />
      ))}
      {elsewhere.length > 0 && (
        <section className="grid gap-2 rounded-lg border border-border bg-surface p-4">
          <h3 className="flex items-center gap-2 text-base font-semibold">
            <DoorOpen aria-hidden="true" className="size-5 shrink-0" />
            {t("rental.doorsTitle")}
          </h3>
          <ul className="grid gap-1">
            {elsewhere.map((problem) => (
              <li key={`${problem.vehicleId} ${problem.name}`}>
                {t(`rental.door.${problem.status}`, {
                  thing: problem.name,
                  vehicle: nameOf(problem.vehicleId),
                })}
              </li>
            ))}
          </ul>
        </section>
      )}
      {answer.refused.length > 0 && (
        <Alert tone="warning" title={t("rental.leftOutTitle")}>
          {answer.refused.map((refused) => nameOf(refused.vehicle_id)).join(", ")}
        </Alert>
      )}
    </div>
  );
}

function OptionCard({
  title,
  option,
  vehicle,
  plan,
  main,
  doors,
}: {
  title: string;
  option: RentalOption;
  vehicle: string;
  plan: { listId: string; name: string } | null;
  main: boolean;
  doors: readonly DoorProblem[];
}) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const percent = new Intl.NumberFormat(language, { style: "percent", maximumFractionDigits: 0 });
  const trips = option.plans.length;
  // A missing fill rate is left out, never shown as 0 %.
  const share = (of: RentalOption, index: number) => {
    const rate = of.fill_rates[index];
    return rate === undefined ? null : percent.format(rate);
  };
  return (
    <article
      className={cn(
        "grid gap-3 rounded-lg border-2 bg-surface p-4 text-surface-foreground shadow-panel",
        main ? "border-primary" : "border-border",
      )}
    >
      <header className="flex items-start gap-3">
        <Truck aria-hidden="true" className="mt-1 size-6 shrink-0 text-primary" />
        <div className="min-w-0">
          <p className="text-sm font-semibold text-muted-foreground">{title}</p>
          <h3 className="text-2xl font-bold break-words">{vehicle}</h3>
        </div>
      </header>
      {trips === 1 ? (
        <p className="text-base">
          {share(option, 0) === null
            ? t("rental.oneTripOnly")
            : t("rental.oneTrip", { share: share(option, 0) })}
        </p>
      ) : (
        <ol className="grid gap-3">
          {option.plans.map((trip, index) => (
            <li key={index}>
              <p className="font-semibold">
                {share(option, index) === null
                  ? t("rental.tripOnly", { number: index + 1 })
                  : t("rental.trip", { number: index + 1, share: share(option, index) })}
              </p>
              <p className="text-base">
                {tripContents(trip.plan)
                  .map((line) => t("rental.tripLine", { count: line.count, name: line.name }))
                  .join(", ")}
              </p>
            </li>
          ))}
        </ol>
      )}
      {option.licence_warning && <LicenceWarning licence={option.licence} />}
      {doors.length > 0 && (
        // LO-04: what passes the doors only tilted, or not at all, is said on the card itself.
        <Alert tone="warning" title={t("rental.doorsTitle")}>
          <ul className="grid gap-1">
            {doors.map((problem) => (
              <li key={problem.name}>
                {t(`rental.doorHere.${problem.status}`, { thing: problem.name })}
              </li>
            ))}
          </ul>
        </Alert>
      )}
      {plan === null ? (
        <p className="text-sm">{t("rental.twoTripsSteps")}</p>
      ) : (
        <ShowSteps
          vehicleId={option.vehicle_id}
          listId={plan.listId}
          name={plan.name}
          primary={!option.licence_warning}
        />
      )}
    </article>
  );
}

function licenceName(licence: RentalOption["licence"], t: TFunction): string {
  return licence === null ? t("rental.licence.unknown") : t(`rental.licence.${licence}`);
}

// LO-05: never a quiet hint. The answer still shows the vehicle; the user decides.
function LicenceWarning({ licence }: { licence: RentalOption["licence"] }) {
  const { t } = useTranslation();
  return (
    <Alert
      tone="warning"
      title={
        licence === null
          ? t("rental.licenceUnknownTitle")
          : t("rental.licenceTitle", { licence: licenceName(licence, t) })
      }
    >
      {t("rental.licenceBody")}
    </Alert>
  );
}

function ShowSteps({
  vehicleId,
  listId,
  name,
  primary,
}: {
  vehicleId: string;
  listId: string;
  name: string;
  primary: boolean;
}) {
  const { t } = useTranslation();
  const { api } = useServices();
  const navigate = useNavigate();
  const abort = useAbort();
  const store = useMutation({
    mutationFn: () => storePlan(api, { name, listId, vehicleId }, abort.current.signal),
    onSuccess: (answer) => {
      // Only a plan that loads everything becomes the user's steps: a refused plan is never a
      // loading instruction (CLAUDE.md 2.2), and one that leaves things out (the list or the
      // vehicle changed since the question) would end with "all loaded" (ADR-0045).
      if (answer.status === "validated") {
        void navigate(rentalPlanPath(answer.id));
      }
    },
  });
  return (
    <div className="grid gap-2">
      <Button
        size="lg"
        variant={primary ? "primary" : "secondary"}
        className={BIG_BUTTON}
        loading={store.isPending}
        onClick={() => {
          if (!store.isPending) {
            store.mutate();
          }
        }}
      >
        {store.isPending ? t("rental.preparing") : t("rental.showSteps")}
        <ArrowRight aria-hidden="true" />
      </Button>
      {store.data?.status === "refused" && (
        <Alert tone="danger" title={t("rental.planRefused")}>
          {t("rental.planRefusedBody")}
        </Alert>
      )}
      {store.data?.status === "incomplete" && (
        <Alert tone="danger" title={t("rental.planChanged")}>
          {t("rental.planChangedBody")}
        </Alert>
      )}
      {store.error !== null && (
        <Problem
          error={store.error}
          onRetry={() => {
            store.mutate();
          }}
          retrying={false}
        />
      )}
    </div>
  );
}
