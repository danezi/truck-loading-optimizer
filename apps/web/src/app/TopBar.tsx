import { Layers, Search, Settings, Truck } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink } from "react-router";

import { Tooltip } from "../components/ui/tooltip";
import { cn } from "../lib/utils";
import { ApiStatus } from "./ApiStatus";
import { shortcutText } from "./commands";
import { PALETTE_SHORTCUT, useShell } from "./shell-context";

const CONTROL =
  "focus-ring relative inline-flex h-11 min-w-11 shrink-0 items-center justify-center gap-2 " +
  "rounded-md px-3 text-sm font-medium text-muted-foreground transition-colors " +
  "duration-[var(--duration-fast)] ease-standard hover:bg-accent hover:text-accent-foreground " +
  "active:bg-accent";

function navClass({ isActive }: { isActive: boolean }): string {
  return cn(
    CONTROL,
    // Not colour alone: the active page is marked by a bar.
    isActive &&
      "text-foreground after:absolute after:inset-x-3 after:bottom-0 " +
        "after:h-0.5 after:rounded-full after:bg-primary",
  );
}

/** Props of {@link TopBar}. */
export interface TopBarProps {
  /** The page's own part between the navigation and the tools, e.g. the plan's name and figures. */
  children?: ReactNode;
}

/**
 * The bar on top of every screen: product, navigation, the page's own part, commands and server
 * status. With a part of its own the navigation shrinks to icons to leave it the room.
 *
 * @param props - The page's own part.
 * @returns The page header.
 */
export function TopBar({ children }: TopBarProps) {
  const { t } = useTranslation();
  const { openPalette } = useShell();
  const compact = children !== undefined;
  const shortcut = shortcutText(PALETTE_SHORTCUT, t("command.control"), navigator.userAgent);
  const label = compact ? "sr-only" : "max-sm:sr-only";
  return (
    <header className="flex shrink-0 flex-wrap items-center gap-x-2 gap-y-3 rounded-lg bg-surface px-3 py-2 text-surface-foreground shadow-panel">
      <Link
        to="/"
        aria-label={t("nav.home")}
        className="focus-ring flex h-11 min-w-11 shrink-0 items-center justify-center gap-2 rounded-md px-2 font-semibold"
      >
        <Truck aria-hidden="true" className="size-5 text-primary" />
        {!compact && <span className="hidden md:inline">{t("app.name")}</span>}
      </Link>
      <nav aria-label={t("nav.label")} className="flex shrink-0">
        <NavLink to="/" end className={navClass}>
          <Layers aria-hidden="true" className="size-4 shrink-0" />
          <span className={label}>{t("nav.plans")}</span>
        </NavLink>
        <NavLink to="/settings" className={navClass}>
          <Settings aria-hidden="true" className="size-4 shrink-0" />
          <span className={label}>{t("nav.settings")}</span>
        </NavLink>
      </nav>
      {children}
      <div className="ml-auto flex min-w-0 items-center gap-1">
        <ApiStatus compact={compact} />
        <Tooltip text={`${t("command.open")} (${shortcut})`}>
          <button type="button" aria-haspopup="dialog" onClick={openPalette} className={CONTROL}>
            <Search aria-hidden="true" className="size-4 shrink-0" />
            <span className="sr-only">{t("command.open")}</span>
            <kbd className="hidden font-sans text-xs sm:inline">{shortcut}</kbd>
          </button>
        </Tooltip>
      </div>
    </header>
  );
}
