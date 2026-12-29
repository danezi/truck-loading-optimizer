import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { ChoiceField, FieldRow, FormSection } from "../../components/form";
import { formatLength } from "../../lib/units";
import { CheckGroup } from "../integrations/CheckGroup";
import { OPENING_SIDES, type ListDraft, type OpeningSide } from "./list";

/** Props of {@link OpeningsEditor}. */
export interface OpeningsEditorProps {
  /** The list. */
  draft: ListDraft;
  /** Whether the openings can be changed. */
  editable: boolean;
  /** Takes the changed list. */
  onChange: (draft: ListDraft) => void;
}

/** Undeclared means the rear only (ADR-0067). */
const REAR_ONLY: readonly OpeningSide[] = ["rear"];

/** Fork reaches to choose from, in cm: no typing, so nothing to misread (ADR-0068). */
const FORK_REACHES_CM: readonly number[] = [60, 80, 100, 120, 150, 180, 200, 250, 300];

/** Forks reach this far from the side wall when nothing is declared, in cm (engine default, ADR-0068). */
const DEFAULT_FORK_REACH_CM = 120;

/** How far from a side wall a loader reaches a unit carried by hand, in cm (ADR-0068). */
const HAND_REACH_CM = 60;

/** The choice that declares nothing. */
const UNDECLARED = "none";

/**
 * The sides that can be opened at loading and at each stop (ST-05, ADR-0067).
 *
 * A group that declares nothing shows the rear doors ticked and says that they are assumed; the
 * last ticked side cannot be unticked (a declared set has at least one side), and the group says
 * so. When a side is open at loading, the forklift's reach from that side wall can be declared
 * (ADR-0068); undeclared, the plan assumes 120 cm and says so.
 *
 * @param props - The list and the change handler.
 * @returns The card with one group for loading and one per stop.
 */
export function OpeningsEditor({ draft, editable, onChange }: OpeningsEditorProps) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const options = OPENING_SIDES.map((value) => ({ value, label: t(`openings.${value}`) }));
  const hint = (sides: readonly OpeningSide[] | null | undefined) =>
    sides == null
      ? t("openings.default")
      : sides.length === 1 && editable
        ? t("openings.atLeastOne")
        : undefined;
  const group = (
    key: string,
    legend: string,
    sides: readonly OpeningSide[] | null | undefined,
    set: (next: OpeningSide[]) => void,
  ) => (
    <CheckGroup
      key={key}
      legend={legend}
      hint={hint(sides)}
      options={options}
      columns={4}
      disabled={!editable}
      value={sides ?? REAR_ONLY}
      onChange={(next) => {
        // The last side stays: unticking it would leave nothing to load or unload through.
        if (next.length > 0) {
          set(next);
        }
      }}
    />
  );
  return (
    <FormSection title={t("openings.title")} hint={t("openings.hint")}>
      {/* A disabled fieldset keeps read-only values at full contrast (as in the article form). */}
      <fieldset disabled={!editable} className="min-w-0 space-y-6">
        <div className="space-y-4">
          {group("loading", t("openings.loading"), draft.loadingOpenings, (next) => {
            onChange({ ...draft, loadingOpenings: next });
          })}
          {/* Kept in the draft when the sides are unticked again: only read with a side open. */}
          {(draft.loadingOpenings ?? REAR_ONLY).some(
            (side) => side === "left" || side === "right",
          ) && (
            <FieldRow wide>
              <ChoiceField
                name="forkSideReach"
                label={t("openings.forkReach")}
                hint={t("openings.forkReachHint", {
                  hand: formatLength(HAND_REACH_CM, units, language),
                })}
                options={[
                  {
                    value: UNDECLARED,
                    label: t("openings.forkReachDefault", {
                      reach: formatLength(DEFAULT_FORK_REACH_CM, units, language),
                    }),
                  },
                  // A stored reach that is not in the list stays choosable as it is.
                  ...[
                    ...new Set([
                      ...FORK_REACHES_CM,
                      ...(draft.forkSideReachCm == null ? [] : [draft.forkSideReachCm]),
                    ]),
                  ]
                    .toSorted((a, b) => a - b)
                    .map((cm) => ({ value: String(cm), label: formatLength(cm, units, language) })),
                ]}
                value={draft.forkSideReachCm == null ? UNDECLARED : String(draft.forkSideReachCm)}
                onChange={(next) => {
                  onChange({
                    ...draft,
                    forkSideReachCm: next === UNDECLARED ? null : Number(next),
                  });
                }}
              />
            </FieldRow>
          )}
        </div>
        {draft.stops.map((stop, index) =>
          group(
            stop.id,
            t("openings.stop", { number: index + 1, name: stop.name.trim() || stop.id }),
            stop.openings,
            (next) => {
              onChange({
                ...draft,
                stops: draft.stops.map((s) => (s.id === stop.id ? { ...s, openings: next } : s)),
              });
            },
          ),
        )}
      </fieldset>
    </FormSection>
  );
}
