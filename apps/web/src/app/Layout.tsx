import { Layers, Settings, ShieldAlert, Truck } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, Outlet } from "react-router";

import { cn } from "../lib/utils";
import { ApiStatus } from "./ApiStatus";

function navClass({ isActive }: { isActive: boolean }): string {
  return cn(
    "relative inline-flex h-11 items-center gap-2 rounded-md px-3 text-sm font-medium " +
      "text-muted-foreground transition-colors duration-[var(--duration-fast)] ease-standard " +
      "hover:bg-accent hover:text-accent-foreground " +
      "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
    // Not colour alone: the active page is bold and underlined by a bar.
    isActive &&
      "font-semibold text-foreground after:absolute after:inset-x-3 after:bottom-0 " +
        "after:h-0.5 after:rounded-full after:bg-primary",
  );
}

/**
 * The app shell: top bar with the product and navigation, the page, and the decision-support
 * notice on every page (CLAUDE.md 2.8, AR-07).
 *
 * @returns The layout around the current route.
 */
export function Layout() {
  const { t } = useTranslation();
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-6 px-4">
          <Link
            to="/"
            className="flex shrink-0 items-center gap-2 rounded-md font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            <Truck aria-hidden="true" className="size-5 text-primary" />
            <span className="hidden sm:inline">{t("app.name")}</span>
          </Link>
          <nav aria-label={t("nav.label")} className="flex shrink-0 gap-1">
            <NavLink to="/" end className={navClass}>
              <Layers aria-hidden="true" className="size-4" />
              {t("nav.plans")}
            </NavLink>
            <NavLink to="/settings" className={navClass}>
              <Settings aria-hidden="true" className="size-4" />
              {t("nav.settings")}
            </NavLink>
          </nav>
          <div className="ml-auto min-w-0">
            <ApiStatus />
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8">
        <Outlet />
      </main>
      <footer className="border-t border-border bg-surface">
        <p className="mx-auto flex max-w-6xl items-start gap-2 px-4 py-3 text-sm text-muted-foreground">
          <ShieldAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-warning" />
          {t("app.notice")}
        </p>
      </footer>
    </div>
  );
}
