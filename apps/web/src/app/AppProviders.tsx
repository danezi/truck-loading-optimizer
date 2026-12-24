import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { i18n } from "i18next";
import { useEffect, type ReactNode } from "react";
import { I18nextProvider } from "react-i18next";

import { problemKind } from "../api/problem";
import { switchLanguage } from "../i18n";
import { TooltipProvider } from "../components/ui/tooltip";
import { HEALTH_KEY } from "./ApiStatus";
import { ServicesProvider, usePreferences, type Services } from "./context";

/**
 * A TanStack Query client with the app's defaults: one retry, data fresh for 30 s, no refetch on
 * window focus (a loading-bay tablet switches apps often). Queries also run while the browser says it
 * is offline: they then fail and the screen says so, instead of showing a skeleton for ever.
 *
 * When an answer contradicts the server status in the top bar, the status is asked for at once: the
 * two must not say different things until the next check.
 *
 * @returns The query client.
 */
export function createQueryClient(): QueryClient {
  const recheck = (reachable: boolean) => {
    const shown = client.getQueryState(HEALTH_KEY)?.status;
    if (shown === (reachable ? "error" : "success")) {
      void client.invalidateQueries({ queryKey: HEALTH_KEY }, { cancelRefetch: false });
    }
  };
  const client = new QueryClient({
    queryCache: new QueryCache({
      onSuccess: (_data, query) => {
        if (query.queryKey[0] !== HEALTH_KEY[0]) {
          recheck(true);
        }
      },
      onError: (error, query) => {
        if (query.queryKey[0] !== HEALTH_KEY[0] && problemKind(error) === "offline") {
          recheck(false);
        }
      },
    }),
    defaultOptions: {
      queries: {
        retry: 1,
        staleTime: 30_000,
        refetchOnWindowFocus: false,
        networkMode: "always",
      },
    },
  });
  return client;
}

// Keeps i18next, `<html lang>` and the theme class in step with the preferences.
function PreferenceEffects({ i18n }: { i18n: i18n }) {
  const language = usePreferences((p) => p.language);
  const theme = usePreferences((p) => p.theme);
  useEffect(() => {
    // German and French are fetched on first use (ADR-0049). If the file cannot be fetched (no
    // network before the app is cached), the screen stays in its language and the browser reports
    // the error. Only the latest choice may switch: a slower, older fetch must not win.
    let current = true;
    switchLanguage(i18n, language, () => current).then(
      (switched) => {
        if (switched) {
          document.documentElement.lang = language;
        }
      },
      (error: unknown) => {
        if (current) {
          reportError(error);
        }
      },
    );
    return () => {
      current = false;
    };
  }, [i18n, language]);
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const dark = theme === "dark" || (theme === "system" && media.matches);
      document.documentElement.classList.toggle("dark", dark);
    };
    apply();
    media.addEventListener("change", apply);
    return () => {
      media.removeEventListener("change", apply);
    };
  }, [theme]);
  return null;
}

/** Props of {@link AppProviders}. */
export interface AppProvidersProps {
  /** Preferences store and API client. */
  services: Services;
  /** The i18next instance. */
  i18n: i18n;
  /** The query client. */
  queryClient: QueryClient;
  /** The app. */
  children: ReactNode;
}

/**
 * Every provider of the app in one place: services, translations and server state.
 *
 * @param props - The instances to provide and the app.
 * @returns The wrapped app.
 */
export function AppProviders({ services, i18n, queryClient, children }: AppProvidersProps) {
  return (
    <ServicesProvider services={services}>
      <I18nextProvider i18n={i18n}>
        <QueryClientProvider client={queryClient}>
          <PreferenceEffects i18n={i18n} />
          <TooltipProvider>{children}</TooltipProvider>
        </QueryClientProvider>
      </I18nextProvider>
    </ServicesProvider>
  );
}
