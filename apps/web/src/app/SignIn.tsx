import { ArrowRight, Building2, LogIn, UserX } from "lucide-react";
import { useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useLocation, useSearchParams } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { z } from "../lib/zod";

import type { ApiClient } from "../api/client";
import { answered, ApiProblem, problemKind } from "../api/problem";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Checkbox } from "../components/ui/checkbox";
import { Field } from "../components/ui/field";
import { Input } from "../components/ui/input";
import { useForm } from "../lib/useForm";
import { rememberCompany, rememberedCompany, type Account } from "../stores/session";
import { useServices, useSession } from "./context";
import { useOnline } from "./online";
import { revoke } from "./revoke";
import { leaveTo } from "./leave";
import { providerHost, startSso, StorageBlockedError } from "./sso";
import { usePageTitle } from "./usePageTitle";

// The server's own rules; a mistyped number is better found before the server counts an attempt.
const CREDENTIALS = z.object({
  company: z.string().trim().min(1, "required").pipe(z.guid("company")),
  login: z
    .string()
    .trim()
    .min(1, "required")
    .regex(/^[A-Za-z0-9._@-]{3,120}$/, "login"),
  password: z.string().min(1, "required").max(1024, "tooLong"),
});

type Credentials = z.infer<typeof CREDENTIALS>;

/**
 * Sign in and read who that is.
 *
 * @param api - The API client.
 * @param credentials - Company, login and password.
 * @returns The token, the account and when the session ends (ms since 1970).
 * @throws {ApiProblem} If the server refuses.
 */
export async function signIn(
  api: ApiClient,
  credentials: Credentials,
): Promise<{ token: string; account: Account; endsAt: number | null }> {
  const { company, login, password } = credentials;
  const { token, expires_at } = answered(
    await api.POST("/v1/auth/login", { body: { tenant: company, login, password } }),
  );
  try {
    const me = answered(
      await api.GET("/v1/auth/me", { headers: { Authorization: `Bearer ${token}` } }),
    );
    const endsAt = Date.parse(expires_at);
    return {
      token,
      account: { userId: me.user_id, company: me.tenant_id, login, roles: me.roles },
      endsAt: Number.isNaN(endsAt) ? null : endsAt,
    };
  } catch (error) {
    void revoke(api, token); // nobody will use this session: it must not stay open
    throw error;
  }
}

/**
 * The sign-in form (SE-02). After a session has ended it asks the same user to sign in again and
 * keeps what they were doing.
 *
 * @returns The page.
 */
export function SignIn() {
  const { t } = useTranslation();
  const { api, session } = useServices();
  const queryClient = useQueryClient();
  const before = useSession((s) => s.account);
  const [query] = useSearchParams();
  const titleId = useId();
  const [initial] = useState<Credentials>(() => ({
    company: before?.company ?? query.get("company") ?? rememberedCompany(),
    login: before?.login ?? "",
    password: "",
  }));
  const [shown, setShown] = useState(false);
  // Company sign-in needs the number typed above: its error shows on that field (ER-04).
  const [companyFirst, setCompanyFirst] = useState(false);
  const [ssoBusy, setSsoBusy] = useState(false);
  const companyInput = useRef<HTMLInputElement>(null);
  usePageTitle(t("signIn.title"));
  const form = useForm({
    initial,
    schema: CREDENTIALS,
    send: async (credentials) => {
      const { token, account, endsAt } = await signIn(api, credentials);
      rememberCompany(account.company);
      if (before?.userId !== account.userId) {
        queryClient.clear(); // nothing of the one before is shown to another user
      }
      session.getState().start(token, account, endsAt);
      // What was refused while nobody was signed in is asked again.
      await queryClient.invalidateQueries();
    },
  });
  const { values, set, error, problem } = form;
  const online = useOnline();
  const field = (name: keyof Credentials) => ({
    value: values[name],
    onChange: (event: { target: { value: string } }) => {
      set({ [name]: event.target.value });
      if (name === "company") {
        setCompanyFirst(false);
      }
    },
  });
  return (
    <section aria-labelledby={titleId} className="mx-auto max-w-md space-y-6 sm:pt-8">
      <h1 id={titleId} className="text-2xl font-semibold tracking-tight">
        {t("signIn.title")}
      </h1>
      {before !== null && (
        <Alert
          tone="info"
          title={t("signIn.expiredTitle")}
          action={
            <Button
              variant="secondary"
              onClick={() => {
                session.getState().end();
                queryClient.clear();
              }}
            >
              <UserX aria-hidden="true" />
              {t("signIn.discard")}
            </Button>
          }
        >
          {t("signIn.expiredBody")}
        </Alert>
      )}
      {/* Before anyone types: signing in cannot work without a network (NF-04, ADR-0046). The
          button stays enabled; the alert says why it will fail. */}
      {!online && (
        <Alert tone="warning" title={t("api.noNetwork")}>
          {t("signIn.offlineHint")}
        </Alert>
      )}
      <Card className="p-4 shadow-panel sm:p-6">
        <form onSubmit={form.submit} noValidate className="space-y-4">
          {problem !== null && <Alert tone="danger" title={t(refusal(problem.error))} />}
          <Field
            label={t("signIn.company")}
            hint={t("signIn.companyHint")}
            error={error("company") ?? (companyFirst ? t("signIn.ssoCompanyFirst") : undefined)}
          >
            {(control) => (
              <Input
                {...control}
                {...field("company")}
                ref={companyInput}
                autoComplete="off"
                spellCheck={false}
              />
            )}
          </Field>
          <Field label={t("signIn.login")} error={error("login")}>
            {(control) => (
              <Input
                {...control}
                {...field("login")}
                autoFocus={initial.company !== "" && initial.login === ""}
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
              />
            )}
          </Field>
          <Field label={t("signIn.password")} error={error("password")}>
            {(control) => (
              <Input
                {...control}
                {...field("password")}
                type={shown ? "text" : "password"}
                autoFocus={initial.login !== ""}
                autoComplete="current-password"
                autoCapitalize="none"
                spellCheck={false}
              />
            )}
          </Field>
          <Checkbox
            label={t("signIn.showPassword")}
            checked={shown}
            onCheckedChange={(checked) => {
              setShown(checked === true);
            }}
          />
          <Button type="submit" loading={form.sending} disabled={ssoBusy} className="w-full">
            <LogIn aria-hidden="true" />
            {t("signIn.submit")}
          </Button>
        </form>
      </Card>
      <CompanySignIn
        company={values.company}
        blocked={form.sending}
        onBusy={setSsoBusy}
        onCompanyMissing={() => {
          setCompanyFirst(true);
          companyInput.current?.focus();
          companyInput.current?.scrollIntoView({ block: "center" });
        }}
      />
      <p className="text-sm text-muted-foreground">{t("signIn.help")}</p>
    </section>
  );
}

/** Props of {@link CompanySignIn}. */
export interface CompanySignInProps {
  /** The company (tenant) number typed in the form above. */
  company: string;
  /** The password sign-in is running: this one waits. */
  blocked?: boolean;
  /** Told when this sign-in starts or stops running, so the password form waits too. */
  onBusy?: (busy: boolean) => void;
  /** The company number is missing or wrong: the form shows it on its field. */
  onCompanyMissing?: () => void;
}

/**
 * Sign in with the company's identity provider instead of a password (IN-10, ADR-0054): the
 * browser leaves for the provider and comes back to `/auth/callback`.
 *
 * Before leaving it shows the provider's host and asks to continue: a company's administrator
 * chooses that address, so the person checks it is the one their company uses (T34).
 *
 * @param props - See {@link CompanySignInProps}.
 * @returns The divider and the button, the address check, or what went wrong.
 */
export function CompanySignIn({
  company,
  blocked = false,
  onBusy,
  onCompanyMissing,
}: CompanySignInProps) {
  const { t } = useTranslation();
  const { api } = useServices();
  const location = useLocation();
  const [starting, setStarting] = useState(false);
  const [target, setTarget] = useState<{ url: string; host: string; company: string } | null>(null);
  const [problem, setProblem] = useState<{
    key: ReturnType<typeof ssoRefusal>;
    company: string;
  } | null>(null);
  const number = company.trim();
  const running = (busy: boolean) => {
    setStarting(busy);
    onBusy?.(busy);
  };
  const begin = async () => {
    if (!z.guid().safeParse(number).success) {
      setProblem(null);
      onCompanyMissing?.();
      return;
    }
    setProblem(null);
    running(true);
    try {
      const url = await startSso(api, number, `${location.pathname}${location.search}`);
      setTarget({ url, host: providerHost(url), company: number });
      running(false);
    } catch (error) {
      running(false);
      setProblem({ key: ssoRefusal(error), company: number });
    }
  };
  // Shown only for the number it was found for: another number starts afresh.
  const shownProblem = problem?.company === number ? problem.key : null;
  const shownTarget = target?.company === number ? target : null;
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3 text-sm text-muted-foreground" aria-hidden="true">
        <span className="h-px flex-1 bg-border" />
        <span className="shrink-0">{t("signIn.or")}</span>
        <span className="h-px flex-1 bg-border" />
      </div>
      {shownProblem !== null && <Alert tone="danger" title={t(shownProblem)} />}
      {shownTarget === null ? (
        <>
          <Button
            type="button"
            variant="secondary"
            loading={starting}
            disabled={blocked}
            className="h-auto min-h-11 w-full whitespace-normal py-2 text-center"
            onClick={() => void begin()}
          >
            <Building2 aria-hidden="true" />
            {t("signIn.sso")}
          </Button>
          <p className="text-sm text-muted-foreground">{t("signIn.ssoHint")}</p>
        </>
      ) : (
        <Alert
          tone="info"
          title={t("signIn.ssoLeaving", { host: shownTarget.host })}
          action={
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                autoFocus
                onClick={() => {
                  rememberCompany(shownTarget.company);
                  leaveTo(shownTarget.url);
                }}
              >
                {t("signIn.ssoContinue")}
                <ArrowRight aria-hidden="true" />
              </Button>
              <Button
                type="button"
                variant="ghost"
                onClick={() => {
                  setTarget(null);
                }}
              >
                {t("signIn.ssoCancel")}
              </Button>
            </div>
          }
        >
          {t("signIn.ssoLeavingBody")}
        </Alert>
      )}
    </div>
  );
}

function ssoRefusal(error: unknown) {
  if (error instanceof StorageBlockedError) {
    return "signIn.ssoStorage";
  }
  if (error instanceof ApiProblem) {
    if (error.status === 404) {
      return "signIn.ssoNotSetUp";
    }
    if (error.status === 429) {
      return "signIn.tooMany";
    }
    return error.status === 503 ? "signIn.ssoUnavailable" : "signIn.failed";
  }
  return problemKind(error) === "offline" ? "signIn.offline" : "signIn.failed";
}

function refusal(error: unknown) {
  if (error instanceof ApiProblem) {
    if (error.status === 401) {
      return "signIn.refused";
    }
    if (error.status === 429) {
      return "signIn.tooMany";
    }
    return error.status === 503 ? "signIn.busy" : "signIn.failed";
  }
  return problemKind(error) === "offline" ? "signIn.offline" : "signIn.failed";
}
