import { useQueryClient } from "@tanstack/react-query";
import { LoaderCircle, LogIn, RotateCw } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate } from "react-router";

import type { ApiClient } from "../api/client";
import { ApiProblem, problemKind } from "../api/problem";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import type { Tone } from "../components/ui/tone";
import { rememberCompany, rememberedCompany, type Account } from "../stores/session";
import { useServices } from "./context";
import { ProviderCheck, type ProviderTarget } from "./ProviderCheck";
import { finishSso, providerHost, startSso, takePending, type ProviderAnswer } from "./sso";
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

// What an `error` in the address means. OpenID Connect providers send RFC 6749 §4.1.2.1 codes
// ("access_denied" when the person or a policy said no); the API's SAML answer address sends
// "denied" (the provider's failure status; shown as a refusal, never as a cancel), "invalid"
// (it refused the answer) or "busy" (ADR-0055). "server_error" is a passing fault: retryable.
const ERRORS: ReadonlyMap<string, SsoProblem> = new Map([
  ["access_denied", "cancelled"],
  ["denied", "refusedByProvider"],
  ["invalid", "refused"],
  ["busy", "busy"],
  ["temporarily_unavailable", "busy"],
  ["server_error", "failed"],
]);

/**
 * Read the provider's answer from the address once, before it is removed from the address.
 *
 * @param search - The query string.
 * @returns The answer, or why there is none.
 */
export function readAnswer(search: string): { answer: ProviderAnswer } | { problem: SsoProblem } {
  const query = new URLSearchParams(search);
  const error = query.get("error");
  if (error !== null) {
    return { problem: ERRORS.get(error) ?? "refusedByProvider" };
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

// Cancelling is the person's own choice; a busy server or a lost network passes.
function toneOf(problem: SsoProblem): Tone {
  if (problem === "cancelled") {
    return "info";
  }
  return problem === "busy" || problem === "offline" ? "warning" : "danger";
}

// What may work on a second try without anyone changing anything.
const RETRYABLE: ReadonlySet<SsoProblem> = new Set(["busy", "offline", "failed"]);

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
  const [retrying, setRetrying] = useState(false);
  const [target, setTarget] = useState<ProviderTarget | null>(null);
  const tryAgain = useRef<HTMLButtonElement>(null);
  const cancelled = useRef(false);
  const company = rememberedCompany();
  // A new sign-in for the remembered company. Its provider may have changed since, so the
  // address is shown again before leaving (T34). It returns to the start page: the page the
  // person came from was kept with the login that failed.
  const retry = async () => {
    setRetrying(true);
    try {
      const url = await startSso(api, company, "/");
      setTarget({ url, host: providerHost(url), startedAt: Date.now() });
    } catch (error) {
      setProblem(error instanceof ApiProblem && error.status === 404 ? "failed" : problemOf(error));
    }
    setRetrying(false);
  };
  useEffect(() => {
    if (target === null && cancelled.current) {
      cancelled.current = false;
      tryAgain.current?.focus();
    }
  }, [target]);
  usePageTitle(t("sso.title"));

  useEffect(() => {
    // The code and the state leave the address (and the history entry) before anything else.
    void navigate(path, { replace: true });
    if (!("answer" in read)) {
      takePending(null); // the provider refused: the kept login is of no use any more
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
          <div role="status" className="flex items-center gap-3">
            <LoaderCircle
              aria-hidden="true"
              className="size-5 shrink-0 animate-spin text-muted-foreground motion-reduce:animate-none"
            />
            <p>{t("sso.finishing")}</p>
          </div>
        ) : target !== null ? (
          <ProviderCheck
            target={target}
            onCancel={() => {
              cancelled.current = true;
              setTarget(null);
            }}
            onExpired={() => {
              setTarget(null);
              void retry();
            }}
          />
        ) : (
          <>
            <Alert tone={toneOf(problem)} title={t(`sso.${problem}`)}>
              {t(`sso.${problem}Body`)}
            </Alert>
            <div className="flex flex-col gap-2">
              {RETRYABLE.has(problem) && company !== "" && (
                <Button
                  ref={tryAgain}
                  className="w-full"
                  loading={retrying}
                  onClick={() => void retry()}
                >
                  <RotateCw aria-hidden="true" />
                  {t("sso.tryAgain")}
                </Button>
              )}
              <Button
                asChild
                variant={RETRYABLE.has(problem) && company !== "" ? "secondary" : "primary"}
                className="w-full"
              >
                <Link to="/">
                  <LogIn aria-hidden="true" />
                  {t("sso.again")}
                </Link>
              </Button>
            </div>
          </>
        )}
      </Card>
    </section>
  );
}
