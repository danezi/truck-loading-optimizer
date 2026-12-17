import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { ChoiceField, FieldRow, FormSection, NumberField, TextField } from "../../components/form";
import { Button } from "../../components/ui/button";
import { Dialog, DialogClose } from "../../components/ui/dialog";
import { Field } from "../../components/ui/field";
import { Textarea } from "../../components/ui/textarea";
import { numberValue, optionalText, requiredNumber, type NumberValue } from "../../lib/fields";
import type { UnitSystem } from "../../lib/units";
import { useForm } from "../../lib/useForm";
import { z } from "zod";
import { goodsSchema, goodsValues, type GoodsValues } from "../articles/goods";
import { GoodsFields } from "../articles/GoodsFields";
import { PRIORITIES, type IssueCode, type Row, type StopRow } from "./list";
import { useStopName } from "./useStopName";

/** Name of the field to look at for a finding. */
export type FocusField = keyof GoodsValues | "stop";

/** Where a finding is put right. */
export const FIX_FIELD: Readonly<Record<Exclude<IssueCode, "stop_order_assumed">, FocusField>> = {
  missing_dimensions: "length",
  mass_not_estimable: "mass",
  estimated_mass: "mass",
  estimated_dimensions: "length",
  suspicious_density: "mass",
  unknown_fragility: "fragility",
  lying_but_upright: "axis",
  dismantled_parts_too_light: "mass",
  stop_missing: "stop",
};

/** Props of {@link LineDialog}. */
export interface LineDialogProps {
  /** The line to edit. */
  row: Row;
  /** Whether it is a new one. */
  isNew: boolean;
  /** The stops to choose from. */
  stops: readonly StopRow[];
  /** Field to start in. */
  focus: FocusField;
  /** Takes the changed line. */
  onSave: (row: Row) => void;
  /** Closes the dialog. */
  onClose: () => void;
}

interface LineValues {
  goods: GoodsValues;
  quantity: NumberValue;
  stop: string;
  priority: Row["priority"];
  group: string;
  remarks: string;
}

function lineSchema(values: LineValues, row: Row, system: UnitSystem) {
  return z
    .object({
      goods: goodsSchema(values.goods, { system, draft: true, base: row.goods }),
      quantity: requiredNumber({ measure: "plain", system, min: 1, max: 10_000, whole: true }),
      group: optionalText(),
      remarks: optionalText(1000),
    })
    .transform(({ goods, quantity, group, remarks }): Row => ({
      ...row,
      goods,
      quantity,
      group,
      remarks,
      stopId: values.stop === "" ? null : values.stop,
      priority: values.priority,
    }));
}

/**
 * One line of the load list: goods, number of pieces, stop and priority (LI-01). Size and weight may
 * be left empty for now.
 *
 * @param props - The line and what to do with it.
 * @returns The dialog.
 */
export function LineDialog({ row, isNew, stops, focus, onSave, onClose }: LineDialogProps) {
  const { t } = useTranslation();
  const system = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const stopName = useStopName();
  const form = useForm<LineValues, Row>({
    initial: {
      goods: goodsValues(row.goods, system, language),
      quantity: numberValue(row.quantity, "plain", system, language),
      stop: row.stopId ?? "",
      priority: row.priority,
      group: row.group ?? "",
      remarks: row.remarks ?? "",
    },
    schema: (values) => lineSchema(values, row, system),
    send: (changed) => {
      onSave(changed);
    },
  });
  const { values, set, error } = form;
  return (
    <Dialog
      open
      size="lg"
      onOpenChange={(open) => {
        if (!open) {
          onClose();
        }
      }}
      title={isNew ? t("line.new") : t("line.edit", { name: row.goods.designation })}
      description={t("line.hint")}
      closeLabel={t("form.close")}
      initialFocus={`[name="${focus}"]`}
      actions={
        <>
          <DialogClose asChild>
            <Button variant="secondary">{t("form.cancel")}</Button>
          </DialogClose>
          <Button type="submit" form="line-form">
            {isNew ? t("line.add") : t("line.apply")}
          </Button>
        </>
      }
    >
      <form id="line-form" onSubmit={form.submit} noValidate className="space-y-6">
        <FormSection flat title={t("line.how")}>
          <FieldRow>
            <NumberField
              name="quantity"
              label={t("line.quantity")}
              measure="plain"
              value={values.quantity}
              error={error("quantity")}
              onChange={(quantity) => {
                set({ quantity });
              }}
            />
            {stops.length > 0 && (
              <ChoiceField
                name="stop"
                label={t("line.stop")}
                options={[
                  ...(values.stop === "" ? [{ value: "", label: t("line.chooseStop") }] : []),
                  ...stops.map((stop, index) => ({
                    value: stop.id,
                    label: stopName(stop, index),
                  })),
                ]}
                value={values.stop}
                onChange={(stop) => {
                  set({ stop });
                }}
              />
            )}
            <ChoiceField
              name="priority"
              label={t("line.priority")}
              options={PRIORITIES.map((value) => ({ value, label: t(`priority.${value}`) }))}
              value={values.priority}
              onChange={(priority) => {
                set({ priority });
              }}
            />
          </FieldRow>
        </FormSection>
        <GoodsFields
          flat
          draft
          values={values.goods}
          error={(field) => error(`goods.${field}`)}
          onChange={(patch) => {
            set({ goods: { ...values.goods, ...patch } });
          }}
          unNumber={row.goods.rest.dangerous_goods?.un_number ?? null}
        />
        <FormSection flat title={t("line.notes")}>
          <TextField
            name="group"
            label={t("line.group")}
            hint={t("line.groupHint")}
            value={values.group}
            error={error("group")}
            optional
            onChange={(group) => {
              set({ group });
            }}
          />
          <Field label={t("line.remarks")} optional={t("form.optional")} error={error("remarks")}>
            {(control) => (
              <Textarea
                {...control}
                value={values.remarks}
                onChange={(event) => {
                  set({ remarks: event.target.value });
                }}
              />
            )}
          </Field>
        </FormSection>
      </form>
    </Dialog>
  );
}
