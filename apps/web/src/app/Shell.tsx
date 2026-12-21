import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Outlet, useLocation, useNavigate } from "react-router";

import { CommandPalette } from "../components/ui/command-palette";
import { LANGUAGES } from "../i18n";
import type { Theme } from "../stores/preferences";
import {
  CommandsProvider,
  shortcutText,
  usePageCommands,
  useShortcuts,
  type Command,
} from "./commands";
import { usePreferences, useSession } from "./context";
import { navigation } from "./navigation";
import { NavigationProgress } from "./ScreenStatus";
import { MAIN_ID, PALETTE_SHORTCUT, ShellContext } from "./shell-context";

const THEMES: readonly Theme[] = ["light", "dark", "system"];

/**
 * Around every screen: skip link, command palette and keyboard shortcuts (ER-04).
 *
 * @returns The shell with the current screen in it.
 */
export function Shell() {
  return (
    <CommandsProvider>
      <ShellFrame />
    </CommandsProvider>
  );
}

function useAppCommands(): Command[] {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const status = useSession((s) => s.status);
  const account = useSession((s) => s.account);
  const theme = usePreferences((p) => p.theme);
  const language = usePreferences((p) => p.language);
  const setTheme = usePreferences((p) => p.setTheme);
  const setLanguage = usePreferences((p) => p.setLanguage);
  return useMemo(
    () => [
      ...navigation({ status, account }).map(({ to, name }) => ({
        id: `go.${name}`,
        group: t("command.goTo"),
        label: t(`nav.${name}`),
        run: () => void navigate(to),
      })),
      ...(status === "signedIn"
        ? [
            {
              id: "sign-out",
              group: t("command.session"),
              label: t("nav.signOut"),
              run: () => void navigate("/sign-out"),
            },
          ]
        : []),
      ...THEMES.map((value) => ({
        id: `theme.${value}`,
        group: t("settings.theme"),
        label: t(`settings.${value}`),
        current: value === theme,
        run: () => {
          setTheme(value);
        },
      })),
      ...LANGUAGES.map((value) => ({
        id: `language.${value}`,
        group: t("settings.language"),
        label: t(`language.${value}`),
        current: value === language,
        run: () => {
          setLanguage(value);
        },
      })),
    ],
    [t, navigate, status, account, theme, language, setTheme, setLanguage],
  );
}

function ShellFrame() {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const pageCommands = usePageCommands();
  const appCommands = useAppCommands();
  const shortcuts = useMemo<Command[]>(
    () => [
      {
        id: "palette",
        group: "",
        label: "",
        shortcut: PALETTE_SHORTCUT,
        run: () => {
          setOpen((value) => !value);
        },
      },
      ...pageCommands,
      ...appCommands,
    ],
    [pageCommands, appCommands],
  );
  useShortcuts(shortcuts);
  useFocusOnNavigation();
  const shell = useMemo(
    () => ({
      openPalette: () => {
        setOpen(true);
      },
    }),
    [],
  );
  return (
    <ShellContext value={shell}>
      <a
        href={`#${MAIN_ID}`}
        onClick={(event) => {
          // Moves the focus itself: the address stays that of the screen.
          event.preventDefault();
          document.getElementById(MAIN_ID)?.focus();
        }}
        className={
          "focus-ring fixed top-2 left-2 z-(--layer-tooltip) -translate-y-20 rounded-md " +
          "bg-primary px-4 py-3 text-sm font-medium text-primary-foreground focus:translate-y-0"
        }
      >
        {t("app.skip")}
      </a>
      <NavigationProgress />
      <Outlet />
      <CommandPalette
        open={open}
        onOpenChange={setOpen}
        items={[...pageCommands, ...appCommands].map(({ shortcut, ...command }) => ({
          ...command,
          ...(shortcut
            ? { shortcut: shortcutText(shortcut, t("command.control"), navigator.userAgent) }
            : {}),
        }))}
        texts={{
          title: t("command.title"),
          search: t("command.search"),
          empty: t("command.empty"),
          current: (name) => t("command.current", { name }),
        }}
      />
    </ShellContext>
  );
}

// A new page starts at its content, as after a real page load: without this the focus stays on a
// link that may be gone and a screen reader says nothing.
function useFocusOnNavigation(): void {
  const { pathname } = useLocation();
  const last = useRef(pathname);
  useEffect(() => {
    if (last.current !== pathname) {
      last.current = pathname;
      document.getElementById(MAIN_ID)?.focus();
    }
  }, [pathname]);
}
