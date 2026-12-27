import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Save, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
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
import { useForm, type Form } from "../../lib/useForm";
import { useNow } from "../../lib/useNow";
import { useSites } from "../fleet/queries";
import { ActionProblem } from "../integrations/ActionProblem";
import { AdminsOnly } from "../integrations/IntegrationsPage";
import { CopyField } from "./CopyField";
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

const FORM_ID = "sso-form";
const SETUP_KEY = [...SSO_KEY, "setup"] as const;
/** A signing certificate that ends within this many days is flagged. */
const CERTIFICATE_SOON_DAYS = 30;
const DAY_MS = 86_400_000;

/**
 * The company's single sign-on: its OpenID Connect or SAML provider, the rules that give roles,
 * and the addresses to register at the provider (IN-10, SE-02, ADR-0054, ADR-0055, ADR-0056).
 *
 * Only for administrators of every site and every customer, as the API requires: a provider
 * decides who may sign in to the whole company. The client secret is typed, sent and forgotten:
 * the API never gives it back, and the screen only says whether one is stored.
 *
 * @returns The page.
 */
export function SsoPage() {
  const { t } = useTranslation();
  const allowed = useSession((s) => mayManageIntegrations(s.account));
  return allowed ? (
    <SsoEditorPage />
  ) : (
    <Page title={t("ssoSettings.title")} back={{ to: "/settings", label: t("settings.title") }}>
      <AdminsOnly />
    </Page>
  );
}

type Notice = "saved" | "removed";

interface FormState {
  dirty: boolean;
  sending: boolean;
}

// The page and its bar: the Save button and the notices stay mounted while the form is rebuilt
// after each save, so the focus and the announcement are not lost (WCAG 2.4.3, 4.1.3).
function SsoEditorPage() {
  const { t } = useTranslation();
  const loaded = useSsoSetup();
  const [saves, setSaves] = useState(0);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [state, setState] = useState<FormState>({ dirty: false, sending: false });
  const save = useRef<HTMLButtonElement>(null);
  const done = (what: Notice) => {
    setNotice(what);
    setSaves((count) => count + 1);
    // The form is rebuilt: the focus goes to the button that stays.
    requestAnimationFrame(() => {
      save.current?.focus();
    });
  };
  const onState = useRef((next: FormState) => {
    setState(next);
    if (next.dirty) {
      setNotice(null);
    }
  }).current;
  return (
    <Page
      title={t("ssoSettings.title")}
      back={{ to: "/settings", label: t("settings.title") }}
      editor={{
        state: state.dirty ? t("form.unsaved") : undefined,
        notice: notice === null ? null : t(`ssoSettings.${notice}`),
      }}
      actions={
        loaded.data !== undefined && (
          <Button ref={save} type="submit" form={FORM_ID} loading={state.sending}>
            <Save aria-hidden="true" />
            {t("ssoSettings.save")}
          </Button>
        )
      }
    >
      <p className="max-w-prose text-sm text-muted-foreground">{t("ssoSettings.intro")}</p>
      <LoadedContent loaded={loaded}>
        {(setup) => (
          <SsoEditor
            setup={setup}
            version={saves}
            onState={onState}
            onSaved={() => {
              done("saved");
            }}
            onRemoved={() => {
              done("removed");
            }}
            returnFocus={() => save.current}
          />
        )}
      </LoadedContent>
    </Page>
  );
}

interface SsoEditorProps {
  setup: SsoSetup;
  /** Counts the saves and removals: the form starts anew after each, from the stored values. */
  version: number;
  onState: (state: FormState) => void;
  onSaved: () => void;
  onRemoved: () => void;
  returnFocus: () => HTMLElement | null;
}

function SsoEditor({ setup, version, onState, onSaved, onRemoved, returnFocus }: SsoEditorProps) {
  const { t } = useTranslation();
  const [removing, setRemoving] = useState(false);
  const oidc = setup.oidc;
  const saml = setup.saml === "off" ? null : setup.saml;
  const kind: ProviderKind | null = oidc !== null ? "oidc" : saml !== null ? "saml" : null;
  return (
    <div className="space-y-6">
      {kind === null ? (
        <Alert tone="info" title={t("ssoSettings.noneTitle")}>
          <p>{t("ssoSettings.noneBody")}</p>
        </Alert>
      ) : (
        <Overview
          oidc={oidc}
          saml={saml}
          onRemove={() => {
            setRemoving(true);
          }}
        />
      )}
      <SsoForm
        key={version}
        oidc={oidc}
        saml={saml}
        samlOff={setup.saml === "off"}
        onState={onState}
        onSaved={onSaved}
      />
      {kind !== null && (
        <RemoveDialog
          kind={kind}
          open={removing}
          onOpenChange={setRemoving}
          onRemoved={onRemoved}
          returnFocus={returnFocus}
        />
      )}
    </div>
  );
}

interface OverviewProps {
  oidc: OidcView | null;
  saml: SamlView | null;
  onRemove: () => void;
}

// What is stored, what to register at the provider, and the way to remove it.
function Overview({ oidc, saml, onRemove }: OverviewProps) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const enabled = oidc?.enabled ?? saml?.enabled ?? false;
  const updated = oidc?.updated_at ?? saml?.updated_at ?? null;
  const kind = oidc !== null ? "oidc" : "saml";
  return (
    <Card className="space-y-6 p-4 shadow-panel sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h2 className="text-lg font-semibold">{t(`ssoSettings.kind.${kind}`)}</h2>
          <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <Badge tone={enabled ? "success" : "neutral"}>
              {t(enabled ? "ssoSettings.on" : "ssoSettings.off")}
            </Badge>
            {updated !== null && (
              <span className="tabular-nums">
                {t("ssoSettings.updated", { date: formatDateTime(updated, language) })}
              </span>
            )}
          </div>
        </div>
        <Button variant="secondary" onClick={onRemove}>
          <Trash2 aria-hidden="true" />
          {t("ssoSettings.remove")}
        </Button>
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
            <CopyField label={t("ssoSettings.redirectUri")} value={oidc.redirect_uri} />
          ))}
        {saml !== null && (
          <>
            <CopyField label={t("ssoSettings.spEntityId")} value={saml.sp_entity_id} />
            <CopyField label={t("ssoSettings.acsUrl")} value={saml.acs_url} />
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
  const now = useNow();
  return (
    <div className="space-y-3">
      <h3 className="text-base font-medium">{t("ssoSettings.provider")}</h3>
      <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-[max-content_1fr]">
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
      {saml.certificates.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("ssoSettings.noCertificates")}</p>
      ) : (
        <ul className="space-y-2" aria-label={t("ssoSettings.certificates")}>
          {saml.certificates.map((certificate) => {
            const left = (Date.parse(certificate.not_after) - now) / DAY_MS;
            return (
              <li key={certificate.sha256} className="space-y-1 rounded-md border p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium break-all">{certificate.subject}</span>
                  {left < 0 ? (
                    <Badge tone="danger">{t("ssoSettings.certificateExpired")}</Badge>
                  ) : (
                    left < CERTIFICATE_SOON_DAYS && (
                      <Badge tone="warning">{t("ssoSettings.certificateSoon")}</Badge>
                    )
                  )}
                </div>
                <p className="text-muted-foreground tabular-nums">
                  {t("ssoSettings.validUntil", {
                    date: formatDate(certificate.not_after, language),
                  })}
                </p>
                <p className="font-mono text-xs break-all text-muted-foreground">
                  {t("ssoSettings.fingerprint", { value: certificate.sha256 })}
                </p>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

interface RemoveDialogProps {
  kind: ProviderKind;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRemoved: () => void;
  returnFocus: () => HTMLElement | null;
}

// Asked before the provider goes: people without a TLO password can no longer sign in.
function RemoveDialog({ kind, open, onOpenChange, onRemoved, returnFocus }: RemoveDialogProps) {
  const { t } = useTranslation();
  const { api } = useServices();
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: async () => {
      answered(
        kind === "oidc"
          ? await api.DELETE("/v1/auth/oidc/config")
          : await api.DELETE("/v1/auth/saml/config"),
      );
    },
    onSuccess: async () => {
      onOpenChange(false);
      // Gone at once, not after the next answer: the old provider must not stay on the screen.
      queryClient.setQueryData<SsoSetup>(SETUP_KEY, (before) =>
        before === undefined ? before : { ...before, [kind]: null },
      );
      onRemoved();
      await queryClient.invalidateQueries({ queryKey: SSO_KEY });
    },
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (next) {
          remove.reset();
        }
        onOpenChange(next);
      }}
      returnFocus={returnFocus}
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
  );
}

interface SsoFormProps {
  oidc: OidcView | null;
  saml: SamlView | null;
  samlOff: boolean;
  onState: (state: FormState) => void;
  onSaved: () => void;
}

function SsoForm({ oidc, saml, samlOff, onState, onSaved }: SsoFormProps) {
  const { t } = useTranslation();
  const { api } = useServices();
  const queryClient = useQueryClient();
  const sites = useSites();
  const customers = useCustomers();
  const isNew = oidc === null && saml === null;
  // The values sent, for placing the server's refusals: a hidden field shows none.
  const sent = useRef<SsoValues | null>(null);
  const form = useForm<SsoValues, SsoRequest>({
    initial: initialValues(oidc, saml, "oidc"),
    schema: ssoSchema,
    fieldOf: (path) => (sent.current === null ? null : fieldOf(path, sent.current)),
    send: async (request, values) => {
      sent.current = values;
      const saved =
        request.kind === "oidc"
          ? { oidc: answered(await api.PUT("/v1/auth/oidc/config", { body: request.body })) }
          : { saml: answered(await api.PUT("/v1/auth/saml/config", { body: request.body })) };
      guard.release();
      queryClient.setQueryData<SsoSetup>(SETUP_KEY, (before) => ({
        oidc: before?.oidc ?? null,
        saml: before?.saml ?? null,
        ...saved,
      }));
      onSaved();
      await queryClient.invalidateQueries({ queryKey: SSO_KEY });
    },
  });
  const guard = useUnsavedGuard(form.dirty);
  const { values, set, error, dirty, sending } = form;
  useEffect(() => {
    onState({ dirty, sending });
  }, [onState, dirty, sending]);
  const storedEnabled = oidc?.enabled ?? saml?.enabled ?? false;
  const source = (values.kind === "oidc" ? values.roleClaim : values.roleAttribute).trim();
  return (
    <form id={FORM_ID} onSubmit={form.submit} noValidate inert={sending} className="space-y-6">
      {guard.dialog}
      <ActionProblem error={form.problem?.error ?? null} details={form.problem?.rest ?? []} />
      <FormSection
        title={t(isNew ? "ssoSettings.newTitle" : "ssoSettings.editTitle")}
        hint={t("ssoSettings.formHint")}
      >
        {isNew && (
          <RadioGroup
            label={t("ssoSettings.kindLabel")}
            hint={
              samlOff
                ? `${t("ssoSettings.kindHint")} ${t("ssoSettings.samlOff")}`
                : t("ssoSettings.kindHint")
            }
            options={[
              { value: "oidc", label: t("ssoSettings.kind.oidc") },
              { value: "saml", label: t("ssoSettings.kind.saml"), disabled: samlOff },
            ]}
            value={values.kind}
            onValueChange={(kind) => {
              set({ kind });
            }}
          />
        )}
        {values.kind === "oidc" ? (
          <OidcFields form={form} stored={oidc} />
        ) : (
          <SamlFields form={form} stored={saml} />
        )}
      </FormSection>
      <FormSection
        title={t("ssoSettings.rules.section")}
        hint={t("ssoSettings.rules.hint", { source: source || "…" })}
      >
        <RulesEditor
          rules={values.rules}
          onChange={(rules) => {
            set({ rules });
          }}
          sites={sites}
          customers={customers}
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
        {storedEnabled && !values.enabled && (
          <Alert tone="warning" title={t("ssoSettings.turningOff")}>
            <p>{t("ssoSettings.lockout")}</p>
          </Alert>
        )}
      </FormSection>
    </form>
  );
}

type SsoForm = Form<SsoValues>;

function OidcFields({ form, stored }: { form: SsoForm; stored: OidcView | null }) {
  const { t } = useTranslation();
  const { values, set, error } = form;
  const hasSecret = stored?.has_client_secret === true;
  const modes: { value: SecretMode; label: string }[] = [
    ...(hasSecret ? [{ value: "keep" as const, label: t("ssoSettings.secret.keep") }] : []),
    { value: "new", label: t(hasSecret ? "ssoSettings.secret.replace" : "ssoSettings.secret.new") },
    { value: "none", label: t("ssoSettings.secret.none") },
  ];
  return (
    <>
      <TextInput
        form={form}
        field="issuer"
        name="issuer"
        type="url"
        label={t("ssoSettings.issuer")}
        hint={t("ssoSettings.issuerHint")}
      />
      <TextInput form={form} field="clientId" name="client-id" label={t("ssoSettings.clientId")} />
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
              // Not a password of this site: browsers and password managers must neither offer
              // one nor keep it (threat T30), as for the secrets of the integrations.
              autoComplete="off"
              data-1p-ignore="true"
              data-lpignore="true"
              data-bwignore="true"
              spellCheck={false}
              value={values.secret}
              onChange={(event) => {
                set({ secret: event.target.value });
              }}
            />
          )}
        </Field>
      )}
      <TextInput
        form={form}
        field="roleClaim"
        name="role-claim"
        label={t("ssoSettings.roleClaim")}
        hint={t("ssoSettings.roleClaimHint")}
      />
      <TextInput
        form={form}
        field="scopes"
        name="scopes"
        optional
        label={t("ssoSettings.scopes")}
        hint={t("ssoSettings.scopesHint")}
      />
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
        <TextInput
          form={form}
          field="metadataUrl"
          name="metadata-url"
          type="url"
          label={t("ssoSettings.metadata.address")}
          hint={t("ssoSettings.metadata.addressHint")}
        />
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
      <TextInput
        form={form}
        field="roleAttribute"
        name="role-attribute"
        label={t("ssoSettings.roleAttribute")}
        hint={t("ssoSettings.roleAttributeHint")}
      />
    </>
  );
}

type TextKey = "issuer" | "clientId" | "roleClaim" | "scopes" | "metadataUrl" | "roleAttribute";

interface TextInputProps {
  form: SsoForm;
  field: TextKey;
  name: string;
  label: string;
  hint?: string;
  type?: "text" | "url";
  optional?: boolean;
}

// A one-line setting of the provider: addresses and names, never spell-checked.
function TextInput({ form, field, name, label, hint, type = "text", optional }: TextInputProps) {
  const { t } = useTranslation();
  return (
    <Field
      label={label}
      hint={hint}
      error={form.error(field)}
      {...(optional === true ? { optional: t("form.optional") } : {})}
    >
      {(control) => (
        <Input
          {...control}
          name={name}
          type={type}
          autoComplete="off"
          spellCheck={false}
          value={form.values[field]}
          onChange={(event) => {
            form.set({ [field]: event.target.value });
          }}
        />
      )}
    </Field>
  );
}
