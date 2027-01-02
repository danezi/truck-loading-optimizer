import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { ChoiceField, FieldRow, FormSection } from "../../components/form";
import { Button } from "../../components/ui/button";
import { Checkbox } from "../../components/ui/checkbox";
import { Dialog, DialogClose } from "../../components/ui/dialog";
import { Switch } from "../../components/ui/switch";
import type { ListDraft } from "./list";

/**
 * Whether this build offers the lashing mode (ADR-0079 section 4): development and pilot builds
 * only (`VITE_LASHING_MODE=pilot`), until the EN 12195-1 values are compared with the standard.
 */
export const LASHING_MODE_OFFERED: boolean =
  import.meta.env.DEV || import.meta.env.VITE_LASHING_MODE === "pilot";

/** What the user confirms before the mode is on (ADR-0079 section 1), keys under `securing`. */
const CONFIRMATIONS = ["confirmStraps", "confirmProtection", "confirmTrained"] as const;

/** Declared strap values to choose from (daN, as printed on the strap's label): no typing. */
const STF_DAN: readonly number[] = [150, 200, 250, 300, 350, 400, 500];
const LC_DAN: readonly number[] = [1000, 1500, 2000, 2500, 4000, 5000];

/** The choice that declares nothing: the rule set's value applies. */
const UNDECLARED = "none";

/** Props of {@link SecuringEditor}. */
export interface SecuringEditorProps {
  /** The list. */
  draft: ListDraft;
  /** Whether the list can be changed. */
  editable: boolean;
  /** Takes the changed list. */
  onChange: (draft: ListDraft) => void;
  /** Whether the build offers the mode; {@link LASHING_MODE_OFFERED} by default. */
  offered?: boolean;
}

/**
 * The "secured by top-over straps" mode of a load list (AR-05, ADR-0079 sections 1 and 4).
 *
 * Off by default. Turning it on asks for three confirmations in a dialog; turning it off needs
 * none. A build that does not offer the mode shows nothing, unless the list already has it on:
 * then it says so and the mode can only be turned off (never hidden, CLAUDE.md 2.8). With the
 * mode on, the user may say that anti-slip mats are at hand (AR-06, ADR-0082): the plan may then
 * count a column on a mat and lists every mat it relies on.
 *
 * @param props - The list, whether it can be changed and the change handler.
 * @returns The card, or nothing.
 */
export function SecuringEditor({
  draft,
  editable,
  onChange,
  offered = LASHING_MODE_OFFERED,
}: SecuringEditorProps) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const [asking, setAsking] = useState(false);
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set());
  const hintId = useId();
  const securing = draft.securing ?? null;
  const on = securing?.top_over_lashing === true;
  if (!offered && !on) {
    return null;
  }
  const daN = (value: number) =>
    t("securing.daN", { value: new Intl.NumberFormat(language).format(value) });
  const set = (next: Partial<NonNullable<ListDraft["securing"]>>) => {
    onChange({
      ...draft,
      securing: { top_over_lashing: on, anti_slip_mats: false, ...securing, ...next },
    });
  };
  const declared = (
    name: "strap_stf_n" | "strap_lc_n",
    choices: readonly number[],
    disabled: boolean,
  ) => {
    const current = securing?.[name] ?? null;
    return (
      <ChoiceField
        name={name}
        label={t(name === "strap_stf_n" ? "securing.stf" : "securing.lc")}
        hint={t(name === "strap_stf_n" ? "securing.stfHint" : "securing.lcHint")}
        disabled={disabled}
        options={[
          { value: UNDECLARED, label: t("securing.ruleSet") },
          // A stored value that is not in the list stays choosable as it is.
          ...[...new Set([...choices, ...(current === null ? [] : [current / 10])])]
            .toSorted((a, b) => a - b)
            .map((value) => ({ value: String(value), label: daN(value) })),
        ]}
        value={current === null ? UNDECLARED : String(current / 10)}
        onChange={(next) => {
          set({ [name]: next === UNDECLARED ? null : Number(next) * 10 });
        }}
      />
    );
  };
  const all = CONFIRMATIONS.every((key) => ticked.has(key));
  return (
    <FormSection title={t("securing.title")} hint={t("securing.hint")}>
      <div className="space-y-4">
        <Switch
          label={t("securing.mode")}
          description={t(offered ? "securing.modeHint" : "securing.notOffered")}
          checked={on}
          // Off is always possible (a build that does not offer the mode shows it only when on).
          disabled={!editable}
          onCheckedChange={(next) => {
            if (next) {
              setTicked(new Set());
              setAsking(true);
            } else {
              // The declared values go too: with the mode off they would still raise the
              // indicative count (ADR-0079 section 1) while no longer shown anywhere.
              set({
                top_over_lashing: false,
                strap_stf_n: null,
                strap_lc_n: null,
                anti_slip_mats: false,
              });
            }
          }}
        />
        {on && (
          <FieldRow>
            {declared("strap_stf_n", STF_DAN, !editable)}
            {declared("strap_lc_n", LC_DAN, !editable)}
          </FieldRow>
        )}
        {/* Mats count only in the lashing mode (ADR-0082 rule 1): offered only when it is on. */}
        {on && (
          <Switch
            label={t("securing.mats")}
            description={t("securing.matsHint")}
            checked={matsOn(securing)}
            disabled={!editable}
            onCheckedChange={(next) => {
              set({ anti_slip_mats: next });
            }}
          />
        )}
      </div>
      <Dialog
        open={asking}
        onOpenChange={setAsking}
        title={t("securing.confirmTitle")}
        description={t("securing.confirmDescription")}
        closeLabel={t("form.close")}
        actions={
          <>
            <DialogClose asChild>
              <Button variant="secondary">{t("form.cancel")}</Button>
            </DialogClose>
            <Button
              disabled={!all}
              aria-describedby={all ? undefined : hintId}
              onClick={() => {
                set({ top_over_lashing: true });
                setAsking(false);
              }}
            >
              {t("securing.confirm")}
            </Button>
          </>
        }
      >
        <div className="space-y-1">
          {CONFIRMATIONS.map((key) => (
            <Checkbox
              key={key}
              label={t(`securing.${key}`)}
              checked={ticked.has(key)}
              onCheckedChange={(checked) => {
                const next = new Set(ticked);
                if (checked === true) {
                  next.add(key);
                } else {
                  next.delete(key);
                }
                setTicked(next);
              }}
            />
          ))}
          {/* Why the button is disabled, said next to it (WCAG 3.3.2). */}
          {!all && (
            <p id={hintId} className="text-sm text-muted-foreground">
              {t("securing.confirmHint")}
            </p>
          )}
        </div>
      </Dialog>
    </FormSection>
  );
}

/**
 * Whether the list says anti-slip mats are at hand (ADR-0082). The server leaves the key out
 * while it is false, so that older lists keep their bytes; the generated type marks it required
 * because it has a default, so it is read defensively here.
 *
 * @param securing - The list's securing options.
 * @returns True only when the key is present and true.
 */
function matsOn(securing: { anti_slip_mats?: boolean }): boolean {
  return securing.anti_slip_mats === true;
}
