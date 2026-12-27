import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { answered } from "../../api/problem";
import { usePreferences, useServices, useSession } from "../../app/context";
import { FormSection, useUnsavedGuard } from "../../components/form";
import { LoadedContent, Page } from "../../components/page";
import { Alert } from "../../components/ui/alert";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { Dialog, DialogClose } from "../../components/ui/dialog";
import { Field } from "../../components/ui/field";
import { Input } from "../../components/ui/input";
import { RadioGroup } from "../../components/ui/radio-group";
import { Switch } from "../../components/ui/switch";
import { Textarea } from "../../components/ui/textarea";
import { formatDate, formatDateTime } from "../../lib/dates";
import { mayManageIntegrations } from "../../lib/permissions";
import { useForm } from "../../lib/useForm";
import { useSites } from "../fleet/queries";
import { ActionProblem } from "../integrations/ActionProblem";
import { AdminsOnly } from "../integrations/IntegrationsPage";
import {
  SSO_KEY,
  useCustomers,
  useSsoSetup,
  type OidcView,
  type ProviderKind,
  type SamlView,
  type SsoSetup,
} from "./queries";
import { RulesEditor } from "./RulesEditor";
import {
  fieldOf,
  initialValues,
  ssoSchema,
  type MetadataMode,
  type SecretMode,
  type SsoRequest,
  type SsoValues,
} from "./values";

/** Address of the single sign-on settings. */
export const SSO_PATH = "/settings/sso";

/**
 * The company's single sign-on: its OpenID Connect or SAML provider, the rules that give roles,
 * and the addresses to register at the provider (IN-10, SE-02, ADR-0054, ADR-0055, ADR-0056).
 *
 * Only for administrators of every site, as the API requires: a provider decides who may sign in
 * to the whole company. The client secret is typed, sent and forgotten: the API never gives it
 * back, and the screen only says whether one is stored.
 *
 * @returns The page.
 */
export function SsoPage() {
  const { t } = useTranslation();
  const allowed = useSession((s) => mayManageIntegrations(s.account));
  return (
    <Page title={t("ssoSettings.title")} back={{ to: "/settings", label: t("settings.title") }}>
      {allowed ? <SsoContent /> : <AdminsOnly />}
    </Page>
  );
}

function SsoContent() {
  const { t } = useTranslation();
  const loaded = useSsoSetup();
  return (
    <>
      <p className="max-w-prose text-sm text-muted-foreground">{t("ssoSettings.intro")}</p>
      <LoadedContent loaded={loaded}>{(setup) => <SsoEditor setup={setup} />}</LoadedContent>
    </>
  );
}

const stored = <T,>(value: T | null | "off"): T | null =>
  value === null || value === "off" ? null : value;

function SsoEditor({ setup }: { setup: SsoSetup }) {
  const { t } = useTranslation();
  const oidc = stored(setup.oidc);
  const saml = stored(setup.saml);
  const [saved, setSaved] = useState(false);
  if (setup.oidc === "off" && setup.saml === "off") {
    return <Alert tone="info" title={t("ssoSettings.serverOff")} />;
  }
  const current: ProviderKind | null = oidc !== null ? "oidc" : saml !== null ? "saml" : null;
  // A new form after every save: the secret typed is gone with the old one.
  const version = oidc?.updated_at ?? saml?.updated_at ?? "new";
  return (
    <div className="space-y-6">
      {saved && <Alert tone="success" title={t("ssoSettings.saved")} />}
      {current === null ? (
        <Alert tone="info" title={t("ssoSettings.noneTitle")}>
          <p>{t("ssoSettings.noneBody")}</p>
        </Alert>
      ) : (
        <Overview
          oidc={oidc}
          saml={saml}
          onRemoved={() => {
            setSaved(false);
          }}
        />
      )}
      <SsoForm
        key={version}
        oidc={oidc}
        saml={saml}
        offered={setup.oidc === "off" ? "saml" : "oidc"}
        samlOff={setup.saml === "off"}
        oidcOff={setup.oidc === "off"}
        onSaving={() => {
          setSaved(false);
        }}
        onSaved={() => {
          setSaved(true);
        }}
      />
    </div>
  );
}

interface OverviewProps {
  oidc: OidcView | null;
  saml: SamlView | null;
  onRemoved: () => void;
}

// What is stored, what to register at the provider, and the way to remove it.
function Overview({ oidc, saml, onRemoved }: OverviewProps) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const enabled = oidc?.enabled ?? saml?.enabled ?? false;
  const updated = oidc?.updated_at ?? saml?.updated_at ?? null;
  const kind = oidc !== null ? "oidc" : "saml";
  return (
    <Card className="space-y-4 p-4 shadow-panel sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h2 className="text-lg font-semibold">{t(`ssoSettings.kind.${kind}`)}</h2>
          <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <Badge tone={enabled ? "success" : "warning"}>
              {t(enabled ? "ssoSettings.on" : "ssoSettings.off")}
            </Badge>
            {updated !== null && (
              <span className="tabular-nums">
                {t("ssoSettings.updated", { date: formatDateTime(updated, language) })}
              </span>
            )}
          </div>
        </div>
        <RemoveProvider kind={kind} onRemoved={onRemoved} />
      </div>
      <div className="space-y-3">
        <h3 className="text-base font-medium">{t("ssoSettings.register")}</h3>
        <p className="max-w-prose text-sm text-muted-foreground">
          {t(`ssoSettings.registerHint.${kind}`)}
        </p>
        {oidc !== null &&
          (oidc.redirect_uri === null ? (
            <Alert tone="warning" title={t("ssoSettings.noAddress")} />
          ) : (
            <Address label={t("ssoSettings.redirectUri")} value={oidc.redirect_uri} />
          ))}
        {saml !== null && (
          <>
            <Address label={t("ssoSettings.spEntityId")} value={saml.sp_entity_id} />
            <Address label={t("ssoSettings.acsUrl")} value={saml.acs_url} />
          </>
        )}
      </div>
      {saml !== null && <SamlState saml={saml} language={language} />}
      {oidc !== null && (
        <p className="text-sm text-muted-foreground">
          {t(oidc.has_client_secret ? "ssoSettings.secretStored" : "ssoSettings.publicClient")}
        </p>
      )}
    </Card>
  );
}

// The provider's own data, read from its metadata, and whether reading it again works.
function SamlState({ saml, language }: { saml: SamlView; language: string }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-3">
      <h3 className="text-base font-medium">{t("ssoSettings.provider")}</h3>
      <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[auto_1fr]">
        <dt className="text-muted-foreground">{t("ssoSettings.idpEntityId")}</dt>
        <dd className="break-all">{saml.idp_entity_id}</dd>
        <dt className="text-muted-foreground">{t("ssoSettings.ssoUrl")}</dt>
        <dd className="break-all">{saml.sso_url}</dd>
        <dt className="text-muted-foreground">{t("ssoSettings.metadataSource")}</dt>
        <dd className="break-all">{saml.metadata_url ?? t("ssoSettings.metadataPasted")}</dd>
      </dl>
      {saml.metadata_url !== null &&
        (saml.refresh_error === null ? (
          saml.metadata_refreshed_at !== null && (
            <p className="text-sm text-muted-foreground tabular-nums">
              {t("ssoSettings.refreshedAt", {
                date: formatDateTime(saml.metadata_refreshed_at, language),
              })}
            </p>
          )
        ) : (
          <Alert tone="warning" title={t("ssoSettings.refreshFailed")}>
            <p>{t("ssoSettings.refreshFailedBody")}</p>
            <p lang="en" className="break-words">
              {saml.refresh_error}
            </p>
          </Alert>
        ))}
      <h4 className="text-sm font-medium">{t("ssoSettings.certificates")}</h4>
      <ul className="space-y-2" aria-label={t("ssoSettings.certificates")}>
        {saml.certificates.map((certificate) => (
          <li key={certificate.sha256} className="rounded-md border p-3 text-sm">
            <p className="font-medium break-all">{certificate.subject}</p>
            <p className="text-muted-foreground tabular-nums">
              {t("ssoSettings.validUntil", { date: formatDate(certificate.not_after, language) })}
            </p>
            <p className="font-mono text-xs break-all text-muted-foreground">
              {t("ssoSettings.fingerprint", { value: certificate.sha256 })}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}

// An address to register at the provider, read-only, with a copy button.
function Address({ label, value }: { label: string; value: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState<boolean | null>(null);
  return (
    <Field label={label} {...(copied === false ? { hint: t("ssoSettings.copyByHand") } : {})}>
      {(control) => (
        <div className="flex gap-2">
          <Input
            {...control}
            readOnly
            value={value}
            className="font-mono text-sm"
            onFocus={(event) => {
              event.target.select();
            }}
          />
          <Button
            type="button"
            variant="secondary"
            aria-label={t("ssoSettings.copy", { what: label })}
            onClick={() => {
              navigator.clipboard.writeText(value).then(
                () => {
                  setCopied(true);
                },
                () => {
                  setCopied(false);
                },
              );
            }}
          >
            {copied === true ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
            <span aria-live="polite">
              {copied === true ? t("integrations.copiedShort") : t("integrations.copy")}
            </span>
          </Button>
        </div>
      )}
    </Field>
  );
}

function RemoveProvider({ kind, onRemoved }: { kind: ProviderKind; onRemoved: () => void }) {
  const { t } = useTranslation();
  const { api } = useServices();
  const queryClient = useQueryClient();
  const [asking, setAsking] = useState(false);
  const remove = useMutation({
    mutationFn: async () => {
      answered(
        kind === "oidc"
          ? await api.DELETE("/v1/auth/oidc/config")
          : await api.DELETE("/v1/auth/saml/config"),
      );
    },
    onSuccess: async () => {
      setAsking(false);
      onRemoved();
      await queryClient.invalidateQueries({ queryKey: SSO_KEY });
    },
  });
  return (
    <>
      <Button
        variant="secondary"
        onClick={() => {
          remove.reset();
          setAsking(true);
        }}
      >
        <Trash2 aria-hidden="true" />
        {t("ssoSettings.remove")}
      </Button>
      <Dialog
        open={asking}
        onOpenChange={setAsking}
        title={t("ssoSettings.removeTitle")}
        description={t("ssoSettings.removeBody")}
        closeLabel={t("form.close")}
        actions={
          <>
            <DialogClose asChild>
              <Button variant="secondary">{t("form.cancel")}</Button>
            </DialogClose>
            <Button
              variant="danger"
              loading={remove.isPending}
              onClick={() => {
                remove.mutate();
              }}
            >
              {t("ssoSettings.remove")}
            </Button>
          </>
        }
      >
        <ActionProblem error={remove.error} />
      </Dialog>
    </>
  );
}

interface SsoFormProps {
  oidc: OidcView | null;
  saml: SamlView | null;
  offered: ProviderKind;
  oidcOff: boolean;
  samlOff: boolean;
  onSaving: () => void;
  onSaved: () => void;
}

function SsoForm({ oidc, saml, offered, oidcOff, samlOff, onSaving, onSaved }: SsoFormProps) {
  const { t } = useTranslation();
  const { api } = useServices();
  const queryClient = useQueryClient();
  const sites = useSites();
  const customers = useCustomers();
  const isNew = oidc === null && saml === null;
  const form = useForm<SsoValues, SsoRequest>({
    initial: initialValues(oidc, saml, offered),
    schema: ssoSchema,
    fieldOf,
    send: async (request) => {
      onSaving();
      const saved =
        request.kind === "oidc"
          ? { oidc: answered(await api.PUT("/v1/auth/oidc/config", { body: request.body })) }
          : { saml: answered(await api.PUT("/v1/auth/saml/config", { body: request.body })) };
      guard.release();
      queryClient.setQueryData<SsoSetup>([...SSO_KEY, "setup"], (before) => ({
        oidc: before?.oidc ?? null,
        saml: before?.saml ?? null,
        ...saved,
      }));
      onSaved();
      await queryClient.invalidateQueries({ queryKey: SSO_KEY });
    },
  });
  const guard = useUnsavedGuard(form.dirty);
  const { values, set, error } = form;
  const source = values.kind === "oidc" ? values.roleClaim : values.roleAttribute;
  return (
    <form onSubmit={form.submit} noValidate inert={form.sending} className="space-y-6">
      {guard.dialog}
      <FormSection
        title={t(isNew ? "ssoSettings.newTitle" : "ssoSettings.editTitle")}
        hint={t("ssoSettings.formHint")}
      >
        {isNew && (
          <RadioGroup
            label={t("ssoSettings.kindLabel")}
            hint={t("ssoSettings.kindHint")}
            options={[
              { value: "oidc", label: t("ssoSettings.kind.oidc"), disabled: oidcOff },
              { value: "saml", label: t("ssoSettings.kind.saml"), disabled: samlOff },
            ]}
            value={values.kind}
            onValueChange={(kind) => {
              set({ kind });
            }}
          />
        )}
        {isNew && samlOff && (
          <p className="text-sm text-muted-foreground">{t("ssoSettings.samlOff")}</p>
        )}
        {values.kind === "oidc" ? (
          <OidcFields form={form} stored={oidc} />
        ) : (
          <SamlFields form={form} stored={saml} />
        )}
      </FormSection>
      <FormSection title={t("ssoSettings.rules.section")}>
        <RulesEditor
          rules={values.rules}
          onChange={(rules) => {
            set({ rules });
          }}
          source={source}
          sites={sites.data ?? []}
          customers={customers.data ?? []}
          error={error}
        />
      </FormSection>
      <FormSection title={t("ssoSettings.signIn")}>
        <Switch
          label={t("ssoSettings.enabled")}
          description={t("ssoSettings.enabledHint")}
          checked={values.enabled}
          onCheckedChange={(enabled) => {
            set({ enabled });
          }}
        />
      </FormSection>
      <ActionProblem error={form.problem?.error ?? null} details={form.problem?.rest ?? []} />
      <div className="flex flex-wrap gap-3">
        <Button type="submit" loading={form.sending}>
          {t("ssoSettings.save")}
        </Button>
      </div>
    </form>
  );
}

type SsoForm = ReturnType<typeof useForm<SsoValues, SsoRequest>>;

function OidcFields({ form, stored }: { form: SsoForm; stored: OidcView | null }) {
  const { t } = useTranslation();
  const { values, set, error } = form;
  const modes: { value: SecretMode; label: string }[] = [
    ...(stored?.has_client_secret === true
      ? [{ value: "keep" as const, label: t("ssoSettings.secret.keep") }]
      : []),
    {
      value: "new",
      label: t(
        stored?.has_client_secret === true
          ? "ssoSettings.secret.replace"
          : "ssoSettings.secret.new",
      ),
    },
    { value: "none", label: t("ssoSettings.secret.none") },
  ];
  return (
    <>
      <Field
        label={t("ssoSettings.issuer")}
        hint={t("ssoSettings.issuerHint")}
        error={error("issuer")}
      >
        {(control) => (
          <Input
            {...control}
            name="issuer"
            type="url"
            autoComplete="off"
            spellCheck={false}
            value={values.issuer}
            onChange={(event) => {
              set({ issuer: event.target.value });
            }}
          />
        )}
      </Field>
      <Field label={t("ssoSettings.clientId")} error={error("clientId")}>
        {(control) => (
          <Input
            {...control}
            name="client-id"
            autoComplete="off"
            spellCheck={false}
            value={values.clientId}
            onChange={(event) => {
              set({ clientId: event.target.value });
            }}
          />
        )}
      </Field>
      <RadioGroup
        label={t("ssoSettings.secret.label")}
        hint={t("ssoSettings.secret.hint")}
        options={modes}
        value={values.secretMode}
        onValueChange={(secretMode) => {
          set({ secretMode, secret: "" });
        }}
      />
      {values.secretMode === "new" && (
        <Field
          label={t("ssoSettings.secret.value")}
          hint={t("ssoSettings.secret.valueHint")}
          error={error("secret")}
        >
          {(control) => (
            <Input
              {...control}
              name="client-secret"
              type="password"
              autoComplete="new-password"
              spellCheck={false}
              value={values.secret}
              onChange={(event) => {
                set({ secret: event.target.value });
              }}
            />
          )}
        </Field>
      )}
      <Field
        label={t("ssoSettings.roleClaim")}
        hint={t("ssoSettings.roleClaimHint")}
        error={error("roleClaim")}
      >
        {(control) => (
          <Input
            {...control}
            name="role-claim"
            autoComplete="off"
            spellCheck={false}
            value={values.roleClaim}
            onChange={(event) => {
              set({ roleClaim: event.target.value });
            }}
          />
        )}
      </Field>
      <Field
        label={t("ssoSettings.scopes")}
        optional={t("form.optional")}
        hint={t("ssoSettings.scopesHint")}
        error={error("scopes")}
      >
        {(control) => (
          <Input
            {...control}
            name="scopes"
            autoComplete="off"
            spellCheck={false}
            value={values.scopes}
            onChange={(event) => {
              set({ scopes: event.target.value });
            }}
          />
        )}
      </Field>
    </>
  );
}

function SamlFields({ form, stored }: { form: SsoForm; stored: SamlView | null }) {
  const { t } = useTranslation();
  const { values, set, error } = form;
  const modes: { value: MetadataMode; label: string }[] = [
    ...(stored === null ? [] : [{ value: "keep" as const, label: t("ssoSettings.metadata.keep") }]),
    { value: "url", label: t("ssoSettings.metadata.url") },
    { value: "xml", label: t("ssoSettings.metadata.xml") },
  ];
  return (
    <>
      <RadioGroup
        label={t("ssoSettings.metadata.label")}
        hint={t("ssoSettings.metadata.hint")}
        options={modes}
        value={values.metadataMode}
        onValueChange={(metadataMode) => {
          set({ metadataMode });
        }}
      />
      {values.metadataMode === "url" && (
        <Field
          label={t("ssoSettings.metadata.address")}
          hint={t("ssoSettings.metadata.addressHint")}
          error={error("metadataUrl")}
        >
          {(control) => (
            <Input
              {...control}
              name="metadata-url"
              type="url"
              autoComplete="off"
              spellCheck={false}
              value={values.metadataUrl}
              onChange={(event) => {
                set({ metadataUrl: event.target.value });
              }}
            />
          )}
        </Field>
      )}
      {values.metadataMode === "xml" && (
        <Field
          label={t("ssoSettings.metadata.document")}
          hint={t("ssoSettings.metadata.documentHint")}
          error={error("metadataXml")}
        >
          {(control) => (
            <Textarea
              {...control}
              name="metadata-xml"
              rows={8}
              spellCheck={false}
              className="font-mono text-xs"
              value={values.metadataXml}
              onChange={(event) => {
                set({ metadataXml: event.target.value });
              }}
            />
          )}
        </Field>
      )}
      <Field
        label={t("ssoSettings.roleAttribute")}
        hint={t("ssoSettings.roleAttributeHint")}
        error={error("roleAttribute")}
      >
        {(control) => (
          <Input
            {...control}
            name="role-attribute"
            autoComplete="off"
            spellCheck={false}
            value={values.roleAttribute}
            onChange={(event) => {
              set({ roleAttribute: event.target.value });
            }}
          />
        )}
      </Field>
    </>
  );
}
