import { useMutation } from "@tanstack/react-query";
import type { TFunction } from "i18next";
import { Ban, Box, PackageOpen, TriangleAlert } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { usePreferences, useServices, useSession } from "../../app/context";
import { Problem } from "../../components/problem";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { Select } from "../../components/ui/select";
import { Skeleton } from "../../components/ui/skeleton";
import { TONES } from "../../components/ui/tone";
import { may, PLAN_WRITERS } from "../../lib/permissions";
import { formatLength, formatMass, formatSize, KG_PER_POUND } from "../../lib/units";
import { cn } from "../../lib/utils";
import {
  addItem,
  areaIsSmaller,
  gapsOf,
  hintText,
  itemChoices,
  suggestPlaces,
  type FreeSpace,
  type FreeSpaces,
  type ItemChoice,
  type Suggestion,
} from "./fill";
import type { LoadedPlan } from "./queries";
import { alongOf, placeText, poseOf } from "./steps";

/** A place for one more item, shown in the picture before it is loaded. */
export interface PlacePreview {
  /** The item's choice key. */
  item: string;
  /** Designation of the item. */
  name: string;
  /** The checked place. */
  suggestion: Suggestion;
}

/** Props of {@link FreeSpacePanel}. */
export interface FreeSpacePanelProps {
  /** The plan. */
  view: LoadedPlan;
  /** Its id. */
  planId: string;
  /** The free spaces as the server answers them, with their state. */
  spaces: {
    data: FreeSpaces | undefined;
    error: unknown;
    retry: () => void;
    retrying: boolean;
  };
  /** Rank of the space shown in the picture, or `null`. */
  space: number | null;
  /** Called with the space to show, or `null`. */
  onSpaceChange: (rank: number | null) => void;
  /** The place shown in the picture, or `null`. */
  place: PlacePreview | null;
  /** Called with the place to show, or `null`. */
  onPlaceChange: (place: PlacePreview | null) => void;
  /** Selects the unit of a step, e.g. the one next to a gap. */
  onSelectRank: (rank: number) => void;
  /** Called with the new plan once the item is loaded. */
  onAdded: (planId: string) => void;
}

/**
 * What is still free in a finished load and how to use it: the usable free spaces ranked by reach
 * and size with the load each may take (CF-04, CF-05), the gaps the check wants filled with their
 * securing measure (RP-04), and one more item at a checked place without moving what is loaded
 * (RP-01, RP-02).
 *
 * @param props - The plan, the spaces and what the picture shows.
 * @returns The panel.
 */
export function FreeSpacePanel(props: FreeSpacePanelProps) {
  const { view, spaces } = props;
  const { t } = useTranslation();
  if (view.answer.status === "refused") {
    return <Alert tone="warning" title={t("space.refused")} />;
  }
  return (
    <div className="space-y-6 px-2 [&>section+section]:border-t [&>section+section]:border-border [&>section+section]:pt-5">
      <section aria-labelledby="spaces-title" className="space-y-3">
        <h3 id="spaces-title" className="font-semibold">
          {t("space.title")}
        </h3>
        {/* Mounted from the start, so screen readers announce the count once it arrives. */}
        <p role="status" className="text-sm font-medium tabular-nums empty:hidden">
          {spaces.data === undefined ? "" : countText(spaces.data, t)}
        </p>
        {spaces.data === undefined ? (
          spaces.error === null ? (
            <div role="status" aria-busy="true" className="space-y-2 text-sm">
              <span className="sr-only">{t("space.loading")}</span>
              <Skeleton className="h-14 w-full" />
              <Skeleton className="h-14 w-full" />
              <Skeleton className="h-14 w-full" />
            </div>
          ) : (
            <Problem error={spaces.error} onRetry={spaces.retry} retrying={spaces.retrying} />
          )
        ) : (
          <SpaceList
            found={spaces.data}
            selected={props.space}
            onSelect={(rank) => {
              props.onSpaceChange(rank === props.space ? null : rank);
            }}
          />
        )}
      </section>
      <GapList view={view} onSelectRank={props.onSelectRank} />
      <AddItem
        view={view}
        planId={props.planId}
        place={props.place}
        onPlaceChange={props.onPlaceChange}
        onAdded={props.onAdded}
      />
    </div>
  );
}

function countText(found: FreeSpaces, t: TFunction): string {
  if (found.spaces.length === 0) {
    return "";
  }
  if (!found.loads_checked) {
    return t(found.total === 1 ? "space.countOne" : "space.countMany", { total: found.total });
  }
  return t("space.countLoadable", {
    loadable: found.spaces.filter((space) => space.admissible_load_kg > 0).length,
    shown: found.spaces.length,
  });
}

function SpaceList({
  found,
  selected,
  onSelect,
}: {
  found: FreeSpaces;
  selected: number | null;
  onSelect: (rank: number) => void;
}) {
  const { t } = useTranslation();
  if (found.spaces.length === 0) {
    return <EmptyState icon={PackageOpen} title={t("space.empty")} body={t("space.emptyBody")} />;
  }
  // With checked loads, the spaces that may take one come first; the others only offer volume.
  const loadable = found.loads_checked
    ? found.spaces.filter((space) => space.admissible_load_kg > 0)
    : found.spaces;
  const volumeOnly = found.loads_checked
    ? found.spaces.filter((space) => space.admissible_load_kg <= 0)
    : [];
  const row = (space: FreeSpace) => (
    <SpaceRow
      key={space.rank}
      space={space}
      loadsChecked={found.loads_checked}
      selected={space.rank === selected}
      onSelect={onSelect}
    />
  );
  return (
    <>
      {loadable.length > 0 && <ul aria-label={t("space.title")}>{loadable.map(row)}</ul>}
      {volumeOnly.length > 0 && (
        <div className="space-y-1">
          <h4 className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
            <Ban aria-hidden="true" className="size-4 shrink-0" />
            {t("space.volumeOnly")}
          </h4>
          <ul aria-label={t("space.volumeOnly")} className="text-muted-foreground">
            {volumeOnly.map(row)}
          </ul>
        </div>
      )}
      <p className="text-xs text-muted-foreground">{t("space.note")}</p>
    </>
  );
}

function SpaceRow({
  space,
  loadsChecked,
  selected,
  onSelect,
}: {
  space: FreeSpace;
  loadsChecked: boolean;
  selected: boolean;
  onSelect: (rank: number) => void;
}) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  return (
    <li>
      <button
        type="button"
        aria-pressed={selected}
        onClick={() => {
          onSelect(space.rank);
        }}
        className={cn(
          "focus-ring grid min-h-11 w-full grid-cols-[2rem_1fr] items-start gap-x-3 rounded-md py-2 pr-2 text-left text-sm",
          "transition-colors duration-[var(--duration-fast)] ease-standard hover:bg-accent active:bg-accent",
          selected && "bg-accent font-semibold ring-2 ring-primary ring-inset",
        )}
      >
        <span className="text-right text-muted-foreground tabular-nums">
          <span aria-hidden="true">{space.rank}</span>
          <span className="sr-only">{`${t("space.space", { rank: space.rank })}, `}</span>
        </span>
        <span className="min-w-0">
          <span className="block tabular-nums">{formatSize(sizeOf(space), units, language)}</span>
          <span className="sr-only">, </span>
          <span className="block text-xs font-normal text-muted-foreground">
            {spaceFacts(space, loadsChecked, t, {
              // An upper bound: never rounded up, also after converting to pounds.
              mass: (kg) => formatMass(floorIn(kg, units), units, language),
              length: (cm) => formatLength(Math.floor(cm * 10) / 10, units, language),
            }).join(" · ")}
          </span>
        </span>
      </button>
    </li>
  );
}

// The largest value below `kg` that the shown unit prints exactly (0.1 lb steps for pounds).
function floorIn(kg: number, units: string): number {
  if (units === "metric") {
    return Math.floor(kg);
  }
  return (Math.floor((kg / KG_PER_POUND) * 10) / 10) * KG_PER_POUND - 1e-9;
}

/**
 * The size of a free space as the list shows it (cm).
 *
 * @param space - The space.
 * @returns Length, width and height.
 */
export function sizeOf(space: FreeSpace): [number, number, number] {
  const { length_cm, width_cm, height_cm } = space.box;
  return [length_cm, width_cm, height_cm];
}

function spaceFacts(
  space: FreeSpace,
  loadsChecked: boolean,
  t: TFunction,
  format: { mass: (kg: number) => string; length: (cm: number) => string },
): string[] {
  const reach =
    space.hops === 0
      ? t("space.atOpening")
      : t(space.hops === 1 ? "space.throughOne" : "space.throughMany", { count: space.hops });
  const load = !loadsChecked
    ? t("space.loadUnknown")
    : space.admissible_load_kg > 0
      ? space.load_area !== null && areaIsSmaller(space)
        ? t("space.loadArea", {
            mass: format.mass(space.admissible_load_kg),
            area: `${format.length(space.load_area.length_cm)} × ${format.length(space.load_area.width_cm)}`,
          })
        : t("space.load", { mass: format.mass(space.admissible_load_kg) })
      : t("space.noLoad");
  return [t(space.floor === "floor" ? "space.floor" : "space.onTop"), reach, load];
}

function GapList({
  view,
  onSelectRank,
}: {
  view: LoadedPlan;
  onSelectRank: (rank: number) => void;
}) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  const length = (cm: number) => formatLength(Math.round(cm * 10) / 10, units, language);
  const names = new Map(view.boxes.map((box) => [box.id, nameOf(view, box.lineId)]));
  const gaps = gapsOf(view.simulation, names);
  const simulation = view.simulation;
  const { icon: Warning, text: warning } = TONES.warning;
  return (
    <section aria-labelledby="gaps-title" className="space-y-3">
      <h3 id="gaps-title" className="font-semibold">
        {t("space.gapsTitle")}
      </h3>
      {!simulation?.voidsChecked ? (
        <p className="flex items-start gap-2 text-sm font-medium">
          <Warning aria-hidden="true" className={cn("mt-0.5 size-4 shrink-0", warning)} />
          {t("steps.voidsUnchecked")}
        </p>
      ) : gaps.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {t("space.gapsNone", { gap: length(simulation.maxGapCm ?? 0) })}
        </p>
      ) : (
        <ul className="space-y-3">
          {gaps.map((gap, index) => (
            <li key={`${gap.unitId} ${String(index)}`} className="flex items-start gap-3 text-sm">
              <Warning aria-hidden="true" className={cn("mt-3 size-4 shrink-0", warning)} />
              <div className="min-w-0 flex-1">
                <Button
                  variant="ghost"
                  className="-ml-2 h-auto min-h-11 px-2 text-left font-medium underline underline-offset-4"
                  aria-label={t("space.gapSelect", { rank: gap.rank })}
                  onClick={() => {
                    onSelectRank(gap.rank);
                  }}
                >
                  {t("space.gapStep", { rank: gap.rank, name: gap.name })}
                </Button>
                <p>{hintText(gap.hint, t, length)}</p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function nameOf(view: LoadedPlan, lineId: string): string {
  for (const stop of view.stops) {
    const line = stop.lines.find((entry) => entry.id === lineId);
    if (line !== undefined) {
      return line.name;
    }
  }
  return lineId;
}

function AddItem({
  view,
  planId,
  place,
  onPlaceChange,
  onAdded,
}: {
  view: LoadedPlan;
  planId: string;
  place: PlacePreview | null;
  onPlaceChange: (place: PlacePreview | null) => void;
  onAdded: (planId: string) => void;
}) {
  const { t } = useTranslation();
  const { api } = useServices();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  const mayAdd = useSession((s) => may(s.account, PLAN_WRITERS));
  const itemId = useId();
  const choices = itemChoices(view);
  const hintId = useId();
  const [chosen, setChosen] = useState<ItemChoice | null>(null);
  // Requests still running when the panel goes away are cancelled with it.
  const abort = useRef(new AbortController());
  useEffect(() => {
    const controller = new AbortController();
    abort.current = controller;
    return () => {
      controller.abort();
    };
  }, []);
  const find = useMutation({
    mutationFn: (choice: ItemChoice) =>
      suggestPlaces(api, planId, choice.item, abort.current.signal),
  });
  const add = useMutation({
    mutationFn: ({ choice, rank }: { choice: ItemChoice; rank: number }) =>
      addItem(api, planId, choice.item, rank, abort.current.signal),
    onSuccess: (answer) => {
      // A plan the validator refuses is never shown as the result of "Load it here".
      if (answer.status !== "refused") {
        onPlaceChange(null);
        onAdded(answer.id);
      }
    },
  });
  const refusedAdd = add.data?.status === "refused";
  const length = (cm: number) => formatLength(Math.round(cm * 10) / 10, units, language);
  const found = find.data;
  const { icon: Warning, text: warning } = TONES.warning;
  const summary =
    found === undefined || chosen === null
      ? ""
      : found.suggestions.length > 0
        ? t(found.suggestions.length === 1 ? "space.foundOne" : "space.foundMany", {
            count: found.suggestions.length,
          })
        : found.reason === null
          ? t("space.noPlaceRefused")
          : t("space.noPlace", { reason: t(`reason.${found.reason}` as "reason.no_space") });
  return (
    <section aria-labelledby="add-title" className="space-y-3">
      <h3 id="add-title" className="font-semibold">
        {t("space.addTitle")}
      </h3>
      {!mayAdd ? (
        <p className="text-sm text-muted-foreground">{t("space.readOnly")}</p>
      ) : choices.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("space.noItem")}</p>
      ) : (
        <>
          <div className="grid gap-1 text-sm">
            <label htmlFor={itemId} className="font-medium">
              {t("space.item")}
            </label>
            <Select
              id={itemId}
              value={chosen?.key ?? ""}
              title={chosen?.name}
              onChange={(event) => {
                setChosen(choices.find((choice) => choice.key === event.target.value) ?? null);
                find.reset();
                add.reset();
                onPlaceChange(null);
              }}
            >
              <option value="" disabled>
                {t("space.chooseItem")}
              </option>
              {(["more", "left"] as const).map((kind) => {
                const group = choices.filter((choice) => choice.kind === kind);
                return group.length === 0 ? null : (
                  <optgroup
                    key={kind}
                    label={t(kind === "more" ? "space.groupMore" : "space.groupLeft")}
                  >
                    {group.map((choice) => (
                      <option key={choice.key} value={choice.key}>
                        {choice.name}
                      </option>
                    ))}
                  </optgroup>
                );
              })}
            </Select>
          </div>
          <Button
            variant="secondary"
            disabled={chosen === null}
            loading={find.isPending}
            onClick={() => {
              if (chosen !== null) {
                onPlaceChange(null);
                add.reset();
                find.mutate(chosen);
              }
            }}
          >
            <Box aria-hidden="true" />
            {t("space.find")}
          </Button>
          {/* Mounted from the start, so screen readers announce what a search found. */}
          <p aria-live="polite" className="sr-only">
            {summary}
          </p>
          {find.isError && <Alert tone="danger" title={t("space.findFailed")} />}
          {found !== undefined && chosen !== null && (
            <div className="space-y-2">
              {found.suggestions.length === 0 ? (
                <p className="flex items-start gap-2 text-sm font-medium">
                  <Warning aria-hidden="true" className={cn("mt-0.5 size-4 shrink-0", warning)} />
                  {summary}
                </p>
              ) : (
                <>
                  <h4 className="text-sm font-medium">{t("space.placesTitle")}</h4>
                  <ul aria-label={t("space.placesTitle")}>
                    {found.suggestions.map((suggestion) => {
                      const selected =
                        place?.item === chosen.key && place.suggestion.rank === suggestion.rank;
                      return (
                        <li key={suggestion.rank}>
                          <button
                            type="button"
                            aria-pressed={selected}
                            onClick={() => {
                              onPlaceChange(
                                selected
                                  ? null
                                  : { item: chosen.key, name: chosen.name, suggestion },
                              );
                            }}
                            className={cn(
                              "focus-ring grid min-h-11 w-full grid-cols-[4.5rem_1fr] items-start gap-x-2 rounded-md py-2 pr-2 text-left text-sm",
                              "transition-colors duration-[var(--duration-fast)] ease-standard hover:bg-accent active:bg-accent",
                              selected && "bg-accent font-semibold ring-2 ring-primary ring-inset",
                            )}
                          >
                            <span className="pl-2 whitespace-nowrap">
                              <span aria-hidden="true">
                                {t("space.place", { rank: suggestion.rank })}
                              </span>
                              <span className="sr-only">
                                {`${t("space.place", { rank: suggestion.rank })}, `}
                              </span>
                            </span>
                            <span className="min-w-0 text-xs font-normal text-muted-foreground">
                              {placeLine(suggestion, t, length, language)}
                            </span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                  {found.refused > 0 && (
                    <p className="text-xs text-muted-foreground">
                      {t("space.refusedPlaces", { count: found.refused })}
                    </p>
                  )}
                  {place?.item !== chosen.key && (
                    <p id={hintId} className="text-xs text-muted-foreground">
                      {t("space.choosePlace")}
                    </p>
                  )}
                  <Button
                    disabled={place?.item !== chosen.key}
                    aria-describedby={place?.item !== chosen.key ? hintId : undefined}
                    loading={add.isPending}
                    onClick={() => {
                      if (place !== null) {
                        add.mutate({ choice: chosen, rank: place.suggestion.rank });
                      }
                    }}
                  >
                    {t("space.loadHere")}
                  </Button>
                  {add.isError && <Alert tone="danger" title={t("space.addFailed")} />}
                  {refusedAdd && <Alert tone="warning" title={t("space.addRefused")} />}
                  <p className="flex items-start gap-2 text-xs text-muted-foreground">
                    <TriangleAlert aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
                    {t("space.addNote")}
                  </p>
                </>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}

function placeLine(
  suggestion: Suggestion,
  t: TFunction,
  length: (cm: number) => string,
  language: string,
): string {
  const origin = [suggestion.x_cm, suggestion.y_cm, suggestion.z_cm] as const;
  const where = placeText(origin, suggestion.z_cm < 0.05, t, length, language);
  const turned = t("steps.orientationText", {
    pose: t(`steps.pose.${poseOf(suggestion.rotation)}`),
    along: t(`steps.along.${alongOf(suggestion.rotation)}`),
  });
  const reach =
    suggestion.hops === 0
      ? t("space.atOpening")
      : t(suggestion.hops === 1 ? "space.throughOne" : "space.throughMany", {
          count: suggestion.hops,
        });
  return [where, turned, reach].join(" · ");
}
