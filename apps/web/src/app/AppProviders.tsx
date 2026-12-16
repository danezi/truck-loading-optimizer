import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { i18n } from "i18next";
import { useEffect, type ReactNode } from "react";
import { I18nextProvider } from "react-i18next";

import { TooltipProvider } from "../components/ui/tooltip";
import { ServicesProvider, usePreferences, type Services } from "./context";

/**
 * A TanStack Query client with the app's defaults: one retry, data fresh for 30 s, no refetch on
 * window focus (a loading-bay tablet switches apps often). Queries also run while the browser says it
 * is offline: they then fail and the screen says so, instead of showing a skeleton for ever.
 *
 * @returns The query client.
 */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: 1,
        staleTime: 30_000,
        refetchOnWindowFocus: false,
        networkMode: "always",
      },
    },
  });
}

// Keeps i18next, `<html lang>` and the theme class in step with the preferences.
function PreferenceEffects({ i18n }: { i18n: i18n }) {
  const language = usePreferences((p) => p.language);
  const theme = usePreferences((p) => p.theme);
  useEffect(() => {
    void i18n.changeLanguage(language);
    document.documentElement.lang = language;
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
