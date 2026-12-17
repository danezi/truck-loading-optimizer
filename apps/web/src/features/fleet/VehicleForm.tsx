import { Plus, Save, Trash2 } from "lucide-react";
import { useRef, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { usePreferences, useSession } from "../../app/context";
import {
  ChoiceField,
  FieldRow,
  FormSection,
  NumberField,
  SendProblemNote,
  TextField,
  useUnsavedGuard,
} from "../../components/form";
import { Page, type PageProps } from "../../components/page";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { Checkbox } from "../../components/ui/checkbox";
import type { Measure, NumberValue } from "../../lib/fields";
import { FLEET_WRITERS, may } from "../../lib/permissions";
import { useForm } from "../../lib/useForm";
import { useSites } from "./queries";
import { useSupportNames } from "./useSupportNames";
import {
  BODY_TYPES,
  CATALOGUE_FIELDS,
  catalogueValue,
  isMotorised,
  supportsFor,
  TARE_SOURCES,
  untouched,
  unverified,
  VEHICLE_KINDS,
  vehicleField,
  vehicleSchema,
  withAxle,
  type CatalogEntry,
  type CatalogueName,
  type SupportValues,
  type Vehicle,
  type VehicleResult,
  type VehicleValues,
} from "./vehicle";

const FORM_ID = "vehicle-form";

/** Props of {@link VehicleForm}. */
export interface VehicleFormProps {
  /** Heading of the page. */
  title: string;
  /** Way back. */
  back: NonNullable<PageProps["back"]>;
  /** Buttons before the save button. */
  actions?: ReactNode;
  /** Notes above the form. */
  notes?: ReactNode;
  /** Values to start with. */
  initial: VehicleValues;
  /** The stored vehicle being changed, or `null`. */
  base: Vehicle | null;
  /** The catalogue model being copied, or `null`. */
  entry: CatalogEntry | null;
  /** Whether anything can be changed. */
  editable: boolean;
  /** Saves; leaves the page when it is done. */
  save: (result: VehicleResult, values: VehicleValues) => Promise<void>;
  /** Called when saved, before leaving the page. */
  onSaved: () => Promise<void>;
}

/**
 * The page with the form of a vehicle (FL-01): what it is, cargo space, weights and axles.
 *
 * @param props - Start values and what to do with the result.
 * @returns The page.
 */
export function VehicleForm(props: VehicleFormProps) {
  const { title, back, actions, notes, initial, base, entry, editable, save, onSaved } = props;
  const { t } = useTranslation();
  const system = usePreferences((p) => p.units);
  const form = useForm({
    initial,
    schema: (values) => vehicleSchema(values, { system, base, entry }),
    fieldOf: vehicleField,
    send: async (result, values) => {
      await save(result, values);
      release();
      await onSaved();
    },
  });
  const { dialog, release } = useUnsavedGuard(form.dirty);
  const { values, set, error } = form;
  const open = entry === null ? [] : unverified(entry, values);

  // A number of the cargo space or a weight; a copy says what the catalogue knows about it.
  const number = (name: CatalogueName, measure: Measure = "length") => {
    const status =
      entry === null
        ? undefined
        : values[name].text !== "" && !untouched(values[name])
          ? "user"
          : catalogueValue(entry, CATALOGUE_FIELDS[name])?.status;
    return {
      label: t(`vehicle.${name}`),
      measure,
      value: values[name],
      error: error(name),
      hint: status === undefined ? undefined : t(`valueHint.${status}`),
      caution: status === "unverified",
      onChange: (value: NumberValue) => {
        set({ [name]: value });
      },
    };
  };

  return (
    <Page
      title={title}
      back={back}
      editor={{ state: form.dirty ? t("form.unsaved") : undefined }}
      actions={
        editable && (
          <>
            {actions}
            <Button type="submit" form={FORM_ID} loading={form.sending}>
              <Save aria-hidden="true" />
              {t("form.save")}
            </Button>
          </>
        )
      }
    >
      {notes}
      <form id={FORM_ID} onSubmit={form.submit} noValidate inert={form.sending}>
        <fieldset disabled={!editable} className="min-w-0 space-y-6">
          <SendProblemNote problem={form.problem} />
          <Identity {...{ values, set, error, entry }} />
          <FormSection title={t("vehicle.space")} hint={t("vehicle.spaceHint")}>
            <FieldRow>
              <NumberField {...number("length")} />
              <NumberField {...number("width")} />
              <NumberField {...number("height")} />
            </FieldRow>
            <FieldRow>
              <NumberField {...number("doorWidth")} />
              <NumberField {...number("doorHeight")} />
            </FieldRow>
            {entry === null && values.kind !== "container" && (
              <Checkbox
                label={t("vehicle.openSides")}
                checked={values.openSides}
                onCheckedChange={(checked) => {
                  set({ openSides: checked === true });
                }}
              />
            )}
          </FormSection>
          <FormSection title={t("vehicle.weights")} hint={t("vehicle.weightsHint")}>
            <FieldRow>
              <NumberField {...number("gross", "mass")} />
              <NumberField {...number("tare", "mass")} />
              <NumberField {...number("payload", "mass")} />
              {entry === null && (
                <ChoiceField
                  label={t("vehicle.tareSource")}
                  options={TARE_SOURCES.map((value) => ({
                    value,
                    label: t(`tareSource.${value}`),
                  }))}
                  value={values.tareSource}
                  onChange={(tareSource) => {
                    set({ tareSource });
                  }}
                />
              )}
            </FieldRow>
            {entry !== null && (
              <p className="text-sm text-muted-foreground">{t("vehicle.catalogueTare")}</p>
            )}
          </FormSection>
          {values.supports.length > 0 && <Axles {...{ values, set, error }} />}
          {open.length > 0 && (
            <FormSection title={t("vehicle.confirmTitle")}>
              <Alert tone="warning" title={t("vehicle.confirmWarning")}>
                {open.map((name) => t(`vehicle.${name}`)).join(", ")}
              </Alert>
              <Checkbox
                label={t("vehicle.confirm")}
                error={error("confirmed")}
                checked={values.confirmed}
                onCheckedChange={(checked) => {
                  set({ confirmed: checked === true });
                }}
              />
            </FormSection>
          )}
        </fieldset>
      </form>
      {dialog}
    </Page>
  );
}

interface PartProps {
  values: VehicleValues;
  set: (patch: Partial<VehicleValues>) => void;
  error: (path: string) => string | undefined;
}

function Identity({ values, set, error, entry }: PartProps & { entry: CatalogEntry | null }) {
  const { t } = useTranslation();
  const names = useSupportNames();
  const sites = useSites();
  const account = useSession((s) => s.account);
  const everywhere = may(account, FLEET_WRITERS, null);
  // Only places the user may write to, and the one the vehicle is in.
  const places = (sites.data ?? []).filter(
    (site) => site.id === values.site || may(account, FLEET_WRITERS, site.id),
  );
  const text = (name: "name" | "make" | "model" | "registration", optional = true) => ({
    label: t(`vehicle.${name}`),
    value: values[name],
    error: error(name),
    optional,
    onChange: (value: string) => {
      set({ [name]: value });
    },
  });
  return (
    <FormSection title={t("vehicle.what")}>
      <FieldRow wide>
        <TextField {...text("name", false)} />
        <TextField {...text("registration")} />
        <TextField {...text("make")} />
        {entry === null && <TextField {...text("model")} />}
        {entry === null && (
          <>
            <ChoiceField
              label={t("vehicle.kind")}
              options={VEHICLE_KINDS.map((value) => ({ value, label: t(`vehicleKind.${value}`) }))}
              value={values.kind}
              onChange={(kind) => {
                set({
                  kind,
                  body: kind === "container" ? "container" : replaceContainer(values.body),
                  openSides: kind !== "container" && values.openSides,
                  supports: supportsFor(kind, names),
                });
              }}
            />
            {values.kind !== "container" && (
              <ChoiceField
                label={t("vehicle.body")}
                options={BODY_TYPES.map((value) => ({ value, label: t(`bodyType.${value}`) }))}
                value={replaceContainer(values.body)}
                onChange={(body) => {
                  set({ body, openSides: body === "curtainsider" || body === "flatbed" });
                }}
              />
            )}
          </>
        )}
        {(places.length > 0 || !everywhere) && (
          <ChoiceField
            label={t("vehicle.site")}
            error={error("site")}
            options={[
              ...(everywhere || values.site === ""
                ? [{ value: "", label: t("vehicle.everySite") }]
                : []),
              ...places.map(({ id, name }) => ({ value: id, label: name })),
            ]}
            value={values.site}
            onChange={(site) => {
              set({ site });
            }}
          />
        )}
      </FieldRow>
    </FormSection>
  );
}

const replaceContainer = (body: VehicleValues["body"]) => (body === "container" ? "box" : body);

function Axles({ values, set, error }: PartProps) {
  const { t } = useTranslation();
  const names = useSupportNames();
  const { supports } = values;
  const addRef = useRef<HTMLButtonElement>(null);
  const least = supportsFor(values.kind, names).length;
  const change = (key: string, patch: Partial<SupportValues>) => {
    set({ supports: supports.map((s) => (s.key === key ? { ...s, ...patch } : s)) });
  };
  return (
    <FormSection title={t("vehicle.axles")} hint={t("vehicle.axlesHint")}>
      <ul className="space-y-6">
        {supports.map((support, index) => {
          const group = support.kind === "axle_group";
          const number = (name: "x" | "maxLoad" | "tareLoad" | "axles" | "spacing") => ({
            label: t(`support.${name}`),
            value: support[name],
            error: error(`supports.${String(index)}.${name}`),
            onChange: (value: NumberValue) => {
              change(support.key, { [name]: value });
            },
          });
          return (
            <li
              key={support.key}
              className="space-y-4 border-t border-border pt-4 first:border-0 first:pt-0"
            >
              <div className="flex flex-wrap items-end gap-3">
                <div className="min-w-0 flex-1 basis-48">
                  <TextField
                    label={t(`supportKind.${support.kind}`)}
                    value={support.label}
                    error={error(`supports.${String(index)}.label`)}
                    onChange={(label) => {
                      change(support.key, { label });
                    }}
                  />
                </div>
                {group && supports.length > least && (
                  <Button
                    variant="ghost"
                    onClick={() => {
                      set({ supports: supports.filter((s) => s.key !== support.key) });
                      addRef.current?.focus();
                    }}
                  >
                    <Trash2 aria-hidden="true" />
                    {t("support.remove")}
                  </Button>
                )}
              </div>
              <FieldRow>
                <NumberField {...number("x")} measure="length" signed />
                <NumberField {...number("maxLoad")} measure="mass" />
                <NumberField {...number("tareLoad")} measure="mass" optional />
              </FieldRow>
              {group && (
                <FieldRow>
                  <NumberField {...number("axles")} measure="plain" />
                  {Number(support.axles.text) > 1 && (
                    <NumberField {...number("spacing")} measure="length" optional />
                  )}
                </FieldRow>
              )}
              {group && (
                <div className="flex flex-wrap gap-x-8">
                  <Checkbox
                    label={t("support.steering")}
                    checked={support.steering}
                    onCheckedChange={(checked) => {
                      change(support.key, { steering: checked === true });
                    }}
                  />
                  {isMotorised(values.kind) && (
                    <Checkbox
                      label={t("support.driven")}
                      checked={support.driven}
                      onCheckedChange={(checked) => {
                        change(support.key, { driven: checked === true });
                      }}
                    />
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>
      {supports.length < 8 && (
        <Button
          ref={addRef}
          variant="secondary"
          onClick={() => {
            set({ supports: withAxle(supports, names.rear) });
          }}
        >
          <Plus aria-hidden="true" />
          {t("support.add")}
        </Button>
      )}
    </FormSection>
  );
}
