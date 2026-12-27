import { useQueryClient } from "@tanstack/react-query";
import { LogIn } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate } from "react-router";

import type { ApiClient } from "../api/client";
import { ApiProblem, problemKind } from "../api/problem";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Skeleton } from "../components/ui/skeleton";
import { rememberCompany, type Account } from "../stores/session";
import { useServices } from "./context";
import { finishSso, takePending, type ProviderAnswer } from "./sso";
import { usePageTitle } from "./usePageTitle";

/** Why a company sign-in did not complete. */
export type SsoProblem =
  | "cancelled"
  | "refusedByProvider"
  | "invalidLink"
  | "noRole"
  | "refused"
  | "busy"
  | "offline"
  | "failed";

interface Finished {
  token: string;
  account: Account;
  endsAt: number | null;
  returnTo: string;
}

// No login of this tab waits for this state: the link is old, used, or someone else's.
class InvalidLinkError extends Error {}

// One answer per state: React may run an effect twice, and a code works only once.
const running = new Map<string, Promise<Finished>>();

/**
 * Read the provider's answer from the address once, before it is removed from the address.
 *
 * @param search - The query string.
 * @returns The answer, or the provider's refusal.
 */
export function readAnswer(
  search: string,
): { answer: ProviderAnswer } | { problem: "cancelled" | "refusedByProvider" | "invalidLink" } {
  const query = new URLSearchParams(search);
  const error = query.get("error");
  if (error !== null) {
    // RFC 6749 §4.1.2.1: "access_denied" when the person (or a policy) said no.
    return { problem: error === "access_denied" ? "cancelled" : "refusedByProvider" };
  }
  const code = query.get("code");
  const state = query.get("state");
  if (code === null || state === null) {
    return { problem: "invalidLink" };
  }
  return { answer: { code, state, iss: query.get("iss") } };
}

function problemOf(error: unknown): SsoProblem {
  if (error instanceof InvalidLinkError) {
    return "invalidLink";
  }
  if (error instanceof ApiProblem) {
    if (error.status === 403) {
      return "noRole";
    }
    if (error.status === 401) {
      return "refused";
    }
    return error.status === 503 || error.status === 429 ? "busy" : "failed";
  }
  return problemKind(error) === "offline" ? "offline" : "failed";
}

function finishOnce(api: ApiClient, answer: ProviderAnswer): Promise<Finished> {
  const known = running.get(answer.state);
  if (known !== undefined) {
    return known;
  }
  const pending = takePending(answer.state);
  if (pending === null) {
    return Promise.reject(new InvalidLinkError());
  }
  const finishing = finishSso(api, answer, pending.verifier).then((done) => ({
    ...done,
    returnTo: pending.returnTo,
  }));
  running.set(answer.state, finishing);
  return finishing;
}

/**
 * Where the company's identity provider sends the person back (IN-10, ADR-0054).
 *
 * The code and state are read once and removed from the address at once (they must not stay
 * in the history). The state must be the one this tab kept when the sign-in started; the API
 * then checks everything else and opens the session.
 *
 * @returns The page: a short wait, or what went wrong and a way back.
 */
export function SsoCallback() {
  const { t } = useTranslation();
  const { api, session } = useServices();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const titleId = useId();
  const location = useLocation();
  const [read] = useState(() => readAnswer(location.search));
  const [path] = useState(location.pathname);
  const [problem, setProblem] = useState<SsoProblem | null>(
    "problem" in read ? read.problem : null,
  );
  usePageTitle(t("sso.title"));

  useEffect(() => {
    // The code and the state leave the address (and the history entry) before anything else.
    void navigate(path, { replace: true });
    if (!("answer" in read)) {
      return;
    }
    const finishing = finishOnce(api, read.answer);
    let current = true;
    finishing.then(
      (done) => {
        running.delete(read.answer.state);
        if (!current) {
          return;
        }
        rememberCompany(done.account.company);
        queryClient.clear(); // nothing of anyone before is shown
        session.getState().start(done.token, done.account, done.endsAt);
        void navigate(done.returnTo, { replace: true });
      },
      (error: unknown) => {
        running.delete(read.answer.state);
        if (current) {
          setProblem(problemOf(error));
        }
      },
    );
    return () => {
      current = false;
    };
  }, [api, navigate, path, queryClient, read, session]);

  return (
    <section aria-labelledby={titleId} className="mx-auto max-w-md space-y-6 sm:pt-8">
      <h1 id={titleId} className="text-2xl font-semibold tracking-tight">
        {t("sso.title")}
      </h1>
      <Card className="space-y-4 p-4 shadow-panel sm:p-6">
        {problem === null ? (
          <div role="status" className="space-y-3">
            <p>{t("sso.finishing")}</p>
            <Skeleton className="h-4 w-2/3" />
          </div>
        ) : (
          <>
            <Alert tone={problem === "cancelled" ? "info" : "danger"} title={t(`sso.${problem}`)}>
              {t(`sso.${problem}Body`)}
            </Alert>
            <Button asChild className="w-full">
              <Link to="/">
                <LogIn aria-hidden="true" />
                {t("sso.again")}
              </Link>
            </Button>
          </>
        )}
      </Card>
    </section>
  );
}
