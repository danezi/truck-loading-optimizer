import { useTranslation } from "react-i18next";

import { usePreferences } from "../../app/context";
import { ChoiceField, FieldRow, FormSection, NumberField, TextField } from "../../components/form";
import { Checkbox } from "../../components/ui/checkbox";
import type { NumberValue } from "../../lib/fields";
import { formatMass } from "../../lib/units";
import {
  AXES,
  CATEGORIES,
  FRAGILITIES,
  ON_TOP,
  PACKAGINGS,
  PALLET_TYPES,
  SHAPE_KINDS,
  SOURCES,
  typedSource,
  withPallet,
  type GoodsValues,
} from "./goods";

/** Props of {@link GoodsFields}. */
export interface GoodsFieldsProps {
  /** The form's values. */
  values: GoodsValues;
  /** Changes some of them. */
  onChange: (patch: Partial<GoodsValues>) => void;
  /** Translated error of a field. */
  error: (field: keyof GoodsValues) => string | undefined;
  /** A line of a list: reference, mass and size may be missing for now. */
  draft: boolean;
  /** Without cards, e.g. in a dialog. */
  flat?: boolean;
  /** Lowest weight when the stored one is an estimate (kg), or `null`. */
  massLowKg: number | null;
  /** UN number when the goods are dangerous; the form shows it but cannot change it. */
  unNumber: string | null;
}

type SizeName = "length" | "width" | "height" | "diameter" | "baseLength" | "baseWidth";

/**
 * The fields of goods: what it is, size and weight, and how to handle it (MA-01).
 *
 * @param props - Values, change handler and errors.
 * @returns Three groups of fields.
 */
export function GoodsFields(props: GoodsFieldsProps) {
  const { values, onChange, error, draft, flat = false } = props;
  const { t } = useTranslation();
  const system = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  return (
    <>
      <FormSection flat={flat} title={t("goods.what")}>
        <FieldRow wide>
          <TextField
            label={t("goods.designation")}
            value={values.designation}
            error={error("designation")}
            onChange={(designation) => {
              onChange({ designation });
            }}
          />
          <TextField
            label={t("goods.reference")}
            value={values.reference}
            error={error("reference")}
            optional={draft}
            onChange={(reference) => {
              onChange({ reference });
            }}
          />
          <ChoiceField
            label={t("goods.shape")}
            options={SHAPE_KINDS.map((value) => ({ value, label: t(`shape.${value}`) }))}
            value={values.shape}
            onChange={(shape) => {
              onChange({
                shape,
                ...(shape === "pallet"
                  ? withPallet(values, values.palletType, system, language)
                  : {}),
              });
            }}
          />
        </FieldRow>
      </FormSection>
      <SizeAndWeight {...props} />
      <Handling {...props} />
    </>
  );
}

function SizeAndWeight(props: GoodsFieldsProps) {
  const { values, onChange, error, draft, flat = false, massLowKg } = props;
  const { t } = useTranslation();
  const system = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const round = values.shape === "cylinder";
  const pallet = values.shape === "pallet";
  const sources = SOURCES.map((value) => ({ value, label: t(`source.${value}`) }));
  const size = (field: SizeName) => ({
    name: field,
    label: t(`goods.${field}`),
    measure: "length" as const,
    value: values[field],
    error: error(field),
    onChange: (value: NumberValue) => {
      onChange({ [field]: value, sizeSource: typedSource(values.sizeSource) });
    },
  });
  const { kept } = values.mass;
  const estimate =
    massLowKg !== null && kept?.text === values.mass.text.trim()
      ? t("goods.estimatedMass", {
          low: formatMass(massLowKg, system, language),
          high: formatMass(kept.value, system, language),
        })
      : undefined;
  return (
    <FormSection
      flat={flat}
      title={t("goods.sizeAndWeight")}
      hint={draft ? `${t("goods.sizeHint")} ${t("goods.sizeNeeded")}` : t("goods.sizeHint")}
    >
      {pallet && (
        <FieldRow>
          <ChoiceField
            label={t("goods.palletType")}
            options={PALLET_TYPES.map((value) => ({ value, label: t(`pallet.${value}`) }))}
            value={values.palletType}
            onChange={(palletType) => {
              onChange(withPallet(values, palletType, system, language));
            }}
          />
          {values.palletType === "custom" && <NumberField {...size("baseLength")} />}
          {values.palletType === "custom" && <NumberField {...size("baseWidth")} />}
        </FieldRow>
      )}
      <FieldRow>
        {round && <NumberField {...size("diameter")} />}
        <NumberField {...size("length")} {...(round ? { label: t("goods.axisLength") } : {})} />
        {!round && <NumberField {...size("width")} />}
        {!round && (
          <NumberField {...size("height")} {...(pallet ? { hint: t("goods.palletHeight") } : {})} />
        )}
        <ChoiceField
          label={t("goods.sizeSource")}
          options={sources}
          value={values.sizeSource}
          onChange={(sizeSource) => {
            onChange({ sizeSource });
          }}
        />
      </FieldRow>
      {round && (
        <ChoiceField
          name="axis"
          label={t("goods.axis")}
          options={AXES.map((value) => ({ value, label: t(`axis.${value}`) }))}
          value={values.axis}
          onChange={(axis) => {
            onChange({ axis });
          }}
        />
      )}
      <FieldRow>
        <NumberField
          name="mass"
          label={t("goods.mass")}
          measure="mass"
          value={values.mass}
          error={error("mass")}
          optional={draft && !round}
          hint={estimate ?? (draft && !round ? t("goods.massHint") : undefined)}
          onChange={(mass) => {
            onChange({ mass, massSource: typedSource(values.massSource) });
          }}
        />
        <ChoiceField
          label={t("goods.massSource")}
          options={sources}
          value={values.massSource}
          onChange={(massSource) => {
            onChange({ massSource });
          }}
        />
      </FieldRow>
    </FormSection>
  );
}

function Handling({ values, onChange, error, unNumber, flat = false }: GoodsFieldsProps) {
  const { t } = useTranslation();
  return (
    <FormSection flat={flat} title={t("goods.handling")}>
      <FieldRow wide>
        <ChoiceField
          name="fragility"
          label={t("goods.fragility")}
          hint={values.fragility === "unknown" ? t("goods.fragilityHint") : undefined}
          options={FRAGILITIES.map((value) => ({ value, label: t(`fragility.${value}`) }))}
          value={values.fragility}
          onChange={(fragility) => {
            onChange({ fragility });
          }}
        />
        <ChoiceField
          label={t("goods.packaging")}
          options={PACKAGINGS.map((value) => ({ value, label: t(`packaging.${value}`) }))}
          value={values.packaging}
          onChange={(packaging) => {
            onChange({ packaging });
          }}
        />
      </FieldRow>
      <FieldRow wide>
        <ChoiceField
          label={t("goods.onTop")}
          hint={values.onTop === "unstated" ? t("goods.onTopHint") : undefined}
          options={ON_TOP.map((value) => ({ value, label: t(`onTop.${value}`) }))}
          value={values.onTop}
          onChange={(onTop) => {
            onChange({ onTop });
          }}
        />
        {values.onTop === "allowed" && (
          <NumberField
            label={t("goods.maxOnTop")}
            measure="mass"
            value={values.maxOnTop}
            error={error("maxOnTop")}
            optional
            onChange={(maxOnTop) => {
              onChange({ maxOnTop });
            }}
          />
        )}
      </FieldRow>
      <Checkbox
        label={t("goods.upright")}
        error={error("upright")}
        checked={values.upright}
        onCheckedChange={(checked) => {
          onChange({ upright: checked === true });
        }}
      />
      <fieldset className="min-w-0">
        <legend className="text-sm font-medium">{t("goods.categories")}</legend>
        <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,11rem),1fr))] gap-x-4">
          {CATEGORIES.map((category) => (
            <Checkbox
              key={category}
              label={t(`category.${category}`)}
              checked={values.categories.includes(category)}
              onCheckedChange={(checked) => {
                onChange({
                  categories: CATEGORIES.filter((c) =>
                    c === category ? checked === true : values.categories.includes(c),
                  ),
                });
              }}
            />
          ))}
        </div>
      </fieldset>
      <p className="text-sm text-muted-foreground">
        {unNumber === null ? t("goods.dangerousHint") : t("goods.dangerous", { un: unNumber })}
      </p>
    </FormSection>
  );
}
