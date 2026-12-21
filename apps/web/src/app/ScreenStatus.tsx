/**
 * What the shell shows while a screen's code loads or when it cannot load (CLAUDE.md §8c,
 * ADR-0047).
 *
 * The feature screens are separate files fetched on first use. The fetch can be slow (first visit
 * over the bay's network) or fail (no network before the service worker is installed, a tab left
 * open across a deploy). Each case has its own designed state instead of a blank page or the
 * router's default error page.
 */
import { CircleX } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate, useNavigation, useRouteError } from "react-router";

import { Button } from "../components/ui/button";
import { EmptyState } from "../components/ui/empty-state";
import { Skeleton } from "../components/ui/skeleton";
import { PageFrame } from "./Layout";
import { MAIN_ID } from "./shell-context";

// A navigation shorter than this shows nothing: a bar that flashes for 50 ms is noise.
const PENDING_DELAY_MS = 200;

/**
 * Whether an error is a screen's code that could not be fetched, as browsers word it.
 *
 * @param error - What the router caught.
 * @returns `true` for a failed `import()` (Chromium, Firefox, Safari wordings).
 */
export function isLoadFailure(error: unknown): boolean {
  return (
    error instanceof TypeError &&
    /dynamically imported module|importing a module script failed|error loading dynamically/i.test(
      error.message,
    )
  );
}

/**
 * Shown in place of a screen whose code could not be loaded, or that failed in another way: what
 * happened and what to do, in the user's language, inside the usual frame.
 *
 * "Try again" opens the same address again without reloading the page: a reload would end the
 * session, which lives in memory only (ADR-0038).
 *
 * @returns The error screen.
 */
export function ScreenProblem() {
  const { t } = useTranslation();
  const error = useRouteError();
  const location = useLocation();
  const navigate = useNavigate();
  const kind = isLoadFailure(error) ? "load" : "failed";
  // The error comes from a module, never from user input; the console keeps it for support.
  useEffect(() => {
    console.error(error);
  }, [error]);
  return (
    <PageFrame>
      <div role="alert">
        <EmptyState
          icon={CircleX}
          title={t(`screen.${kind}Title`)}
          body={t(`screen.${kind}Body`)}
          action={
            <div className="flex flex-wrap justify-center gap-3">
              <Button
                onClick={() => {
                  void navigate(location, { replace: true });
                }}
              >
                {t("problem.retry")}
              </Button>
              <Button asChild variant="secondary">
                <Link to="/">{t("screen.home")}</Link>
              </Button>
            </div>
          }
        />
      </div>
    </PageFrame>
  );
}

/**
 * Shown when the app opens at an address whose screen is still loading (a bookmark, a shared
 * link, the dock tablet's start page): the shape of the frame, announced as loading.
 *
 * @returns The placeholder of the frame.
 */
export function ScreenLoading() {
  const { t } = useTranslation();
  return (
    <div className="studio-backdrop flex min-h-dvh flex-col gap-4 bg-fixed p-4">
      <Skeleton className="h-14 w-full rounded-lg" />
      <main
        id={MAIN_ID}
        tabIndex={-1}
        aria-busy="true"
        className="mx-auto w-full max-w-5xl flex-1 space-y-3 py-4 outline-none"
      >
        <p role="status" className="sr-only">
          {t("form.loading")}
        </p>
        <Skeleton className="h-8 w-60" />
        {[1, 2, 3].map((row) => (
          <Skeleton key={row} className="h-16 w-full rounded-lg" />
        ))}
      </main>
    </div>
  );
}

/**
 * A thin bar at the top of the window while the next screen loads, after a short delay so that
 * quick changes show nothing. Without motion it stands still.
 *
 * @returns The bar, or nothing while no screen is loading.
 */
export function NavigationProgress() {
  const { t } = useTranslation();
  const pending = useNavigation().state === "loading";
  const [late, setLate] = useState(false);
  useEffect(() => {
    if (!pending) {
      return;
    }
    const timer = window.setTimeout(() => {
      setLate(true);
    }, PENDING_DELAY_MS);
    return () => {
      window.clearTimeout(timer);
      setLate(false);
    };
  }, [pending]);
  if (!pending || !late) {
    return null;
  }
  return (
    <div
      role="progressbar"
      aria-label={t("form.loading")}
      className="fixed inset-x-0 top-0 z-(--layer-tooltip) h-0.5 overflow-hidden bg-primary/20"
    >
      <div className="h-full w-1/3 animate-travel bg-primary motion-reduce:w-full motion-reduce:animate-none" />
    </div>
  );
}
