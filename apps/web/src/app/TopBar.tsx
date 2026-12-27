import { LogOut, Search, Truck } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink } from "react-router";

import { Tooltip } from "../components/ui/tooltip";
import { cn } from "../lib/utils";
import { ApiStatus } from "./ApiStatus";
import { shortcutText } from "./commands";
import { useSession } from "./context";
import { navigation } from "./navigation";
import { PALETTE_SHORTCUT, useShell } from "./shell-context";

const CONTROL =
  "focus-ring relative inline-flex h-11 min-w-11 shrink-0 items-center justify-center gap-2 " +
  "rounded-md px-3 text-sm font-medium text-muted-foreground transition-colors " +
  "duration-[var(--duration-fast)] ease-standard hover:bg-accent hover:text-accent-foreground " +
  "active:bg-accent";

// Not colour alone: the active page is marked by a bar. Plain classes, not the function NavLink
// also takes: a tooltip around the link cannot merge a function.
const NAV_LINK = cn(
  CONTROL,
  "aria-[current=page]:text-foreground aria-[current=page]:after:absolute",
  "aria-[current=page]:after:inset-x-3 aria-[current=page]:after:bottom-0",
  "aria-[current=page]:after:h-0.5 aria-[current=page]:after:rounded-full",
  "aria-[current=page]:after:bg-primary",
);

// On a phone and a tablet the name stands below the icon: icons alone are a riddle.
const STACKED = "max-lg:h-12 max-lg:flex-col max-lg:gap-0.5 max-lg:px-2 max-sm:flex-1 max-sm:px-1";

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
  const status = useSession((s) => s.status);
  const account = useSession((s) => s.account);
  const compact = children !== undefined;
  const shortcut = shortcutText(PALETTE_SHORTCUT, t("command.control"), navigator.userAgent);
  return (
    <header className="flex shrink-0 flex-wrap items-center gap-x-2 gap-y-3 rounded-lg bg-surface px-3 py-2 text-surface-foreground shadow-panel">
      <Link
        to="/"
        aria-label={t("nav.home")}
        className="focus-ring flex h-11 min-w-11 shrink-0 items-center justify-center gap-2 rounded-md px-2 font-semibold"
      >
        <Truck aria-hidden="true" className="size-5 text-primary" />
        {!compact && <span className="hidden xl:inline">{t("app.name")}</span>}
      </Link>
      <nav
        aria-label={t("nav.label")}
        className={cn("flex shrink-0", !compact && "max-sm:order-last max-sm:w-full")}
      >
        {navigation({ status, account }).map(({ to, icon: Icon, name: key }) => {
          const name = t(`nav.${key}`);
          const link = (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              aria-label={name}
              className={cn(NAV_LINK, !compact && STACKED)}
            >
              <Icon aria-hidden="true" className="size-4 shrink-0" />
              {!compact && (
                <>
                  <span className="max-lg:hidden">{name}</span>
                  <span className="text-xs lg:hidden">{t(`navShort.${key}`)}</span>
                </>
              )}
            </NavLink>
          );
          // Icons alone and short names need the whole name on hover and focus.
          return (
            <Tooltip key={to} text={name}>
              {link}
            </Tooltip>
          );
        })}
      </nav>
      {children}
      <div className="ml-auto flex min-w-0 items-center gap-1">
        <ApiStatus compact={compact} />
        <Tooltip text={`${t("command.open")} (${shortcut})`}>
          <button type="button" aria-haspopup="dialog" onClick={openPalette} className={CONTROL}>
            <Search aria-hidden="true" className="size-4 shrink-0" />
            <span className="sr-only">{t("command.open")}</span>
            <kbd className="hidden font-sans text-xs pointer-fine:sm:inline">{shortcut}</kbd>
          </button>
        </Tooltip>
        {status === "signedIn" && (
          <Tooltip
            text={
              account?.sso === true
                ? t("nav.signOutSso")
                : t("nav.signOutOf", { login: account?.login ?? "" })
            }
          >
            <Link to="/sign-out" className={CONTROL}>
              <LogOut aria-hidden="true" className="size-4 shrink-0" />
              <span className="sr-only">{t("nav.signOut")}</span>
            </Link>
          </Tooltip>
        )}
      </div>
    </header>
  );
}
