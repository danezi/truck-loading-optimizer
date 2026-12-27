import { Plus, Trash2 } from "lucide-react";
import { useId, useRef } from "react";
import { useTranslation } from "react-i18next";

import type { Loaded } from "../../api/useLoaded";
import { FieldRow } from "../../components/form";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { Field } from "../../components/ui/field";
import { FieldNotes } from "../../components/ui/field-notes";
import { Input } from "../../components/ui/input";
import { Select } from "../../components/ui/select";
import { ROLES, type Customer } from "./queries";
import { newRule, RULES_MAX, type RuleValues } from "./values";

/** Props of {@link RulesEditor}. */
export interface RulesEditorProps {
  /** The rules as typed. */
  rules: readonly RuleValues[];
  /** Called with the new rules. */
  onChange: (rules: RuleValues[]) => void;
  /** The company's sites. */
  sites: Loaded<readonly { id: string; name: string }[]>;
  /** Its customers. */
  customers: Loaded<readonly Customer[]>;
  /** Error of a path under `rules`, e.g. `rules.0.value`. */
  error: (path: string) => string | undefined;
}

/**
 * The rules that turn what the provider says about a person into roles (IN-10, SE-02, ADR-0056).
 *
 * Each rule gives one role when the provider sends one value, on every site or one, for every
 * customer or one. A person gets the roles of all rules that match; with none, they cannot sign
 * in. A rule that makes a whole group administrator of the company is flagged: its members can
 * change sign-in itself (threat T34).
 *
 * @param props - The rules, the lists to choose from and the errors.
 * @returns The editor.
 */
export function RulesEditor({ rules, onChange, sites, customers, error }: RulesEditorProps) {
  const { t } = useTranslation();
  const notes = useId();
  const list = useRef<HTMLOListElement>(null);
  const add = useRef<HTMLButtonElement>(null);
  const listError = error("rules");
  const nextKey = Math.max(-1, ...rules.map(({ key }) => key)) + 1;
  const change = (key: number, patch: Partial<RuleValues>) => {
    onChange(rules.map((rule) => (rule.key === key ? { ...rule, ...patch } : rule)));
  };
  // The focus goes to the row that takes the place of a removed one, or to the add button.
  const focusRow = (index: number) => {
    requestAnimationFrame(() => {
      const rows = list.current?.querySelectorAll<HTMLInputElement>("input[name=rule-value]");
      (rows?.[Math.min(index, rows.length - 1)] ?? add.current)?.focus();
    });
  };
  const failed = [sites, customers].find(({ data, error: failure }) => {
    return data === undefined && failure !== null;
  });
  const shownCustomers = (customers.data ?? []).filter(
    (customer) => !customer.archived || rules.some((rule) => rule.customer === customer.id),
  );
  return (
    <div className="space-y-3">
      {failed !== undefined && (
        <Alert
          tone="warning"
          title={t("ssoSettings.rules.listsFailed")}
          action={
            <Button
              type="button"
              variant="secondary"
              loading={sites.retrying || customers.retrying}
              onClick={() => {
                sites.retry();
                customers.retry();
              }}
            >
              {t("ssoSettings.tryAgain")}
            </Button>
          }
        />
      )}
      <ol ref={list} className="space-y-3">
        {rules.map((rule, index) => {
          const number = index + 1;
          const wide = rule.role === "admin" && rule.site === "" && rule.customer === "";
          return (
            <li key={rule.key} className="rounded-lg border bg-surface p-3 sm:p-4">
              <fieldset className="min-w-0 space-y-3">
                <legend className="sr-only">{t("ssoSettings.rules.rule", { number })}</legend>
                <FieldRow>
                  <Field
                    label={t("ssoSettings.rules.value")}
                    error={error(`rules.${String(index)}.value`)}
                  >
                    {(control) => (
                      <Input
                        {...control}
                        name="rule-value"
                        autoComplete="off"
                        maxLength={200}
                        value={rule.value}
                        onChange={(event) => {
                          change(rule.key, { value: event.target.value });
                        }}
                      />
                    )}
                  </Field>
                  <Field
                    label={t("ssoSettings.rules.role")}
                    error={error(`rules.${String(index)}.role`)}
                  >
                    {(control) => (
                      <Select
                        {...control}
                        value={rule.role}
                        onChange={(event) => {
                          const role = ROLES.find((r) => r === event.target.value);
                          if (role !== undefined) {
                            change(rule.key, { role });
                          }
                        }}
                      >
                        {ROLES.map((role) => (
                          <option key={role} value={role}>
                            {t(`ssoSettings.role.${role}`)}
                          </option>
                        ))}
                      </Select>
                    )}
                  </Field>
                  <ListField
                    label={t("ssoSettings.rules.site")}
                    every={t("ssoSettings.rules.allSites")}
                    unknown={t("ssoSettings.rules.unknownSite")}
                    loaded={sites}
                    options={(sites.data ?? []).map(({ id, name }) => ({ id, label: name }))}
                    value={rule.site}
                    onChange={(site) => {
                      change(rule.key, { site });
                    }}
                  />
                  <ListField
                    label={t("ssoSettings.rules.customer")}
                    every={t("ssoSettings.rules.allCustomers")}
                    unknown={t("ssoSettings.rules.unknownCustomer")}
                    loaded={customers}
                    options={shownCustomers.map(({ id, name, reference }) => ({
                      id,
                      label: reference === null ? name : `${name} (${reference})`,
                    }))}
                    value={rule.customer}
                    onChange={(customer) => {
                      change(rule.key, { customer });
                    }}
                  />
                </FieldRow>
                {wide && (
                  <Alert tone="warning" title={t("ssoSettings.rules.wideAdmin")}>
                    <p>{t("ssoSettings.rules.wideAdminBody")}</p>
                  </Alert>
                )}
                <div className="flex justify-end">
                  <Button
                    type="button"
                    variant="ghost"
                    disabled={rules.length === 1}
                    onClick={() => {
                      onChange(rules.filter(({ key }) => key !== rule.key));
                      focusRow(index);
                    }}
                  >
                    <Trash2 aria-hidden="true" />
                    {t("ssoSettings.rules.remove", { number })}
                  </Button>
                </div>
              </fieldset>
            </li>
          );
        })}
      </ol>
      <FieldNotes id={notes} error={listError} />
      <Button
        ref={add}
        type="button"
        variant="secondary"
        disabled={rules.length >= RULES_MAX}
        onClick={() => {
          onChange([...rules, newRule(nextKey)]);
          focusRow(rules.length);
        }}
      >
        <Plus aria-hidden="true" />
        {t("ssoSettings.rules.add")}
      </Button>
    </div>
  );
}

interface ListFieldProps {
  label: string;
  /** The choice that limits nothing, e.g. "Every site". */
  every: string;
  /** Said of a stored id the list does not hold, once the list is there. */
  unknown: string;
  loaded: Loaded<unknown>;
  options: readonly { id: string; label: string }[];
  value: string;
  onChange: (value: string) => void;
}

// A site or a customer: "every", or one from its list. While the list loads the choice waits.
function ListField(props: ListFieldProps) {
  const { label, every, unknown, loaded, options, value, onChange } = props;
  const { t } = useTranslation();
  const ready = loaded.data !== undefined;
  return (
    <Field label={label} {...(ready ? {} : { hint: t("form.loading") })}>
      {(control) => (
        <Select
          {...control}
          value={value}
          disabled={!ready}
          onChange={(event) => {
            onChange(event.target.value);
          }}
        >
          <option value="">{every}</option>
          {options.map((option) => (
            <option key={option.id} value={option.id}>
              {option.label}
            </option>
          ))}
          {value !== "" && !options.some(({ id }) => id === value) && (
            <option value={value}>{ready ? unknown : t("form.loading")}</option>
          )}
        </Select>
      )}
    </Field>
  );
}
