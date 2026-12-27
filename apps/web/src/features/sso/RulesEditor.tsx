import { Plus, Trash2 } from "lucide-react";
import { useId, useRef } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/button";
import { Field } from "../../components/ui/field";
import { FieldNotes, noteIds } from "../../components/ui/field-notes";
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
  /** What the provider sends, e.g. "groups": named in the hint of the value. */
  source: string;
  /** The company's sites; empty while they load. */
  sites: readonly { id: string; name: string }[];
  /** Its customers; empty while they load. */
  customers: readonly Customer[];
  /** Error of a path under `rules`, e.g. `rules.0.value`. */
  error: (path: string) => string | undefined;
}

/**
 * The rules that turn what the provider says about a person into roles (IN-10, SE-02, ADR-0056).
 *
 * Each rule gives one role when the provider sends one value, on every site or one, for every
 * customer or one. A person gets the roles of all rules that match; with none, they cannot sign
 * in. The site and customer stay "every" unless chosen: that is the narrowest the API cannot
 * guess, so the screen says what "every" means.
 *
 * @param props - The rules, the lists to choose from and the errors.
 * @returns The editor.
 */
export function RulesEditor({
  rules,
  onChange,
  source,
  sites,
  customers,
  error,
}: RulesEditorProps) {
  const { t } = useTranslation();
  const legend = useId();
  const list = useRef<HTMLOListElement>(null);
  const listError = error("rules");
  const nextKey = Math.max(-1, ...rules.map(({ key }) => key)) + 1;
  const change = (key: number, patch: Partial<RuleValues>) => {
    onChange(rules.map((rule) => (rule.key === key ? { ...rule, ...patch } : rule)));
  };
  // The focus goes to the row that takes the place of a removed one, or to the add button.
  const focusRow = (index: number) => {
    requestAnimationFrame(() => {
      const rows = list.current?.querySelectorAll<HTMLInputElement>("input[name=rule-value]");
      const row = rows?.[Math.min(index, rows.length - 1)];
      (row ?? list.current?.parentElement?.querySelector<HTMLElement>("[data-add-rule]"))?.focus();
    });
  };
  const visibleCustomers = customers.filter(
    (customer) => !customer.archived || rules.some((rule) => rule.customer === customer.id),
  );
  return (
    <div
      role="group"
      aria-labelledby={legend}
      aria-describedby={noteIds({ id: legend, error: listError })}
      className="space-y-3"
    >
      <div className="space-y-1">
        <p id={legend} className="text-sm font-medium">
          {t("ssoSettings.rules.title")}
        </p>
        <p className="max-w-prose text-sm text-muted-foreground">
          {t("ssoSettings.rules.hint", { source: source.trim() || "…" })}
        </p>
      </div>
      <ol ref={list} className="space-y-3">
        {rules.map((rule, index) => {
          const number = index + 1;
          return (
            <li key={rule.key} className="rounded-lg border bg-surface p-3 sm:p-4">
              <fieldset className="space-y-3">
                <legend className="sr-only">{t("ssoSettings.rules.rule", { number })}</legend>
                <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,12rem),1fr))] gap-3">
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
                  <Field label={t("ssoSettings.rules.site")}>
                    {(control) => (
                      <Select
                        {...control}
                        value={rule.site}
                        onChange={(event) => {
                          change(rule.key, { site: event.target.value });
                        }}
                      >
                        <option value="">{t("ssoSettings.rules.allSites")}</option>
                        {sites.map((site) => (
                          <option key={site.id} value={site.id}>
                            {site.name}
                          </option>
                        ))}
                        {rule.site !== "" && !sites.some(({ id }) => id === rule.site) && (
                          <option value={rule.site}>{t("ssoSettings.rules.unknownSite")}</option>
                        )}
                      </Select>
                    )}
                  </Field>
                  <Field label={t("ssoSettings.rules.customer")}>
                    {(control) => (
                      <Select
                        {...control}
                        value={rule.customer}
                        onChange={(event) => {
                          change(rule.key, { customer: event.target.value });
                        }}
                      >
                        <option value="">{t("ssoSettings.rules.allCustomers")}</option>
                        {visibleCustomers.map((customer) => (
                          <option key={customer.id} value={customer.id}>
                            {customer.reference === null
                              ? customer.name
                              : `${customer.name} (${customer.reference})`}
                          </option>
                        ))}
                        {rule.customer !== "" &&
                          !customers.some(({ id }) => id === rule.customer) && (
                            <option value={rule.customer}>
                              {t("ssoSettings.rules.unknownCustomer")}
                            </option>
                          )}
                      </Select>
                    )}
                  </Field>
                </div>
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
      <FieldNotes id={legend} error={listError} />
      <Button
        type="button"
        variant="secondary"
        data-add-rule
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
