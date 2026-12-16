/**
 * Commands: everything the user can do, in one list for the command palette and the keyboard
 * shortcuts (ER-04). The shell adds the commands of the whole app, a page adds its own while it
 * is open.
 */
import { createContext, use, useEffect, useMemo, useState, type ReactNode } from "react";
import { create, type StoreApi, type UseBoundStore } from "zustand";

/**
 * A shortcut is always pressed with Ctrl (Cmd on a Mac): single letters would clash with speech
 * input and screen readers (WCAG 2.1.4).
 */
export interface Shortcut {
  /** The letter, lower case, e.g. `"k"`. */
  key: string;
  /** Also needs Alt (Option on a Mac). */
  alt?: boolean;
}

/** Something the user can do. */
export interface Command {
  /** Unique id. */
  id: string;
  /** Translated heading, e.g. "Go to". */
  group: string;
  /** Translated name, e.g. "Settings". */
  label: string;
  /** Whether this choice is the one in use, e.g. the current theme. */
  current?: boolean;
  /** Its shortcut, if any. */
  shortcut?: Shortcut;
  /** Does it. */
  run: () => void;
}

interface CommandRegistry {
  sources: ReadonlyMap<symbol, readonly Command[]>;
  add: (source: symbol, commands: readonly Command[]) => void;
  remove: (source: symbol) => void;
}

type RegistryStore = UseBoundStore<StoreApi<CommandRegistry>>;

function createRegistry(): RegistryStore {
  return create<CommandRegistry>()((set) => ({
    sources: new Map(),
    add: (source, commands) => {
      set((state) => ({ sources: new Map(state.sources).set(source, commands) }));
    },
    remove: (source) => {
      set((state) => {
        const sources = new Map(state.sources);
        sources.delete(source);
        return { sources };
      });
    },
  }));
}

const CommandsContext = createContext<RegistryStore | null>(null);

function useRegistry(): RegistryStore {
  const store = use(CommandsContext);
  if (store === null) {
    throw new Error("commands need a CommandsProvider above them");
  }
  return store;
}

/**
 * Holds the commands of the open page.
 *
 * @param props - The app.
 * @returns The provider.
 */
export function CommandsProvider({ children }: { children: ReactNode }) {
  const [store] = useState(createRegistry);
  return <CommandsContext value={store}>{children}</CommandsContext>;
}

/**
 * Offer commands while the calling component is shown.
 *
 * @param commands - The commands; memoise the list (`useMemo`), a new list registers again.
 */
export function useCommands(commands: readonly Command[]): void {
  const store = useRegistry();
  const [source] = useState(() => Symbol("commands"));
  useEffect(() => {
    const { add, remove } = store.getState();
    add(source, commands);
    return () => {
      remove(source);
    };
  }, [store, source, commands]);
}

/**
 * The commands of the open page.
 *
 * @returns The commands registered with {@link useCommands}.
 */
export function usePageCommands(): Command[] {
  const sources = useRegistry()((state) => state.sources);
  return useMemo(() => [...sources.values()].flat(), [sources]);
}

/**
 * Whether a key press is a shortcut.
 *
 * @param event - The key press.
 * @param shortcut - The shortcut.
 * @returns `true` when the letter and the modifier keys match.
 */
export function isShortcut(
  event: Pick<KeyboardEvent, "key" | "code" | "ctrlKey" | "metaKey" | "altKey" | "shiftKey">,
  shortcut: Shortcut,
): boolean {
  const alt = shortcut.alt ?? false;
  // With Option a Mac types another character, so the key's position decides there.
  const letter =
    event.key.toLowerCase() === shortcut.key ||
    (alt && event.code === `Key${shortcut.key.toUpperCase()}`);
  return letter && event.ctrlKey !== event.metaKey && event.altKey === alt && !event.shiftKey;
}

/**
 * Run commands from the keyboard, anywhere in the app.
 *
 * @param commands - The commands whose shortcuts react.
 */
export function useShortcuts(commands: readonly Command[]): void {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const command = commands.find((c) => c.shortcut && isShortcut(event, c.shortcut));
      if (command === undefined) {
        return;
      }
      // Ctrl+K and Ctrl+B are browser shortcuts too.
      event.preventDefault();
      if (!event.repeat) {
        command.run();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [commands]);
}

/**
 * Whether the keyboard has a Cmd key.
 *
 * @param userAgent - The browser's user agent.
 * @returns `true` for a Mac, an iPad or an iPhone.
 */
export function hasCommandKey(userAgent: string): boolean {
  return /Macintosh|iPad|iPhone/.test(userAgent);
}

/**
 * A shortcut as text.
 *
 * @param shortcut - The shortcut.
 * @param control - Name of the Ctrl key in the user's language ("Strg" in German).
 * @param userAgent - The browser's user agent.
 * @returns For example `"Ctrl Alt B"` or `"⌥ ⌘ B"`.
 */
export function shortcutText(shortcut: Shortcut, control: string, userAgent: string): string {
  const mac = hasCommandKey(userAgent);
  const alt = shortcut.alt ? [mac ? "⌥" : "Alt"] : [];
  const keys = mac ? [...alt, "⌘"] : [control, ...alt];
  return [...keys, shortcut.key.toUpperCase()].join(" ");
}
