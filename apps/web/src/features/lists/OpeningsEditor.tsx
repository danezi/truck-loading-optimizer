import { useTranslation } from "react-i18next";

import { FormSection } from "../../components/form";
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

/**
 * The sides that can be opened at loading and at each stop (ST-05, ADR-0067).
 *
 * A group that declares nothing shows the rear doors ticked and says that they are assumed; the
 * last ticked side cannot be unticked (a declared set has at least one side), and the group says
 * so.
 *
 * @param props - The list and the change handler.
 * @returns The card with one group for loading and one per stop.
 */
export function OpeningsEditor({ draft, editable, onChange }: OpeningsEditorProps) {
  const { t } = useTranslation();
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
      <div className="space-y-6">
        {group("loading", t("openings.loading"), draft.loadingOpenings, (next) => {
          onChange({ ...draft, loadingOpenings: next });
        })}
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
      </div>
    </FormSection>
  );
}
