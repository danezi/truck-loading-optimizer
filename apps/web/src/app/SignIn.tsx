import { LogIn, UserX } from "lucide-react";
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";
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
            error={error("company")}
          >
            {(control) => (
              <Input {...control} {...field("company")} autoComplete="off" spellCheck={false} />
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
          <Button type="submit" loading={form.sending} className="w-full">
            <LogIn aria-hidden="true" />
            {t("signIn.submit")}
          </Button>
        </form>
      </Card>
      <p className="text-sm text-muted-foreground">{t("signIn.help")}</p>
    </section>
  );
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
