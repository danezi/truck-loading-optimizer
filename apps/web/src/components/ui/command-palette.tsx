import { Check, Search } from "lucide-react";
import { Dialog as Primitive } from "radix-ui";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";

import { cn } from "../../lib/utils";

/** One entry of the {@link CommandPalette}. */
export interface PaletteItem {
  /** Unique id. */
  id: string;
  /** Heading it is listed under, e.g. "Go to". */
  group: string;
  /** What it does, e.g. "Settings". */
  label: string;
  /** Whether this choice is the one in use; marked with a tick. */
  current?: boolean;
  /** Its shortcut as text, e.g. "Ctrl B". */
  shortcut?: string;
  /** Does it. */
  run: () => void;
}

/** Props of {@link CommandPalette}. */
export interface CommandPaletteProps {
  /** Whether it is open. */
  open: boolean;
  /** Called when it opens or closes. */
  onOpenChange: (open: boolean) => void;
  /** Every command; entries of one group follow each other. */
  items: readonly PaletteItem[];
  /** Translated texts. */
  texts: {
    /** Name of the dialog. */
    title: string;
    /** Placeholder and name of the search field. */
    search: string;
    /** Shown when nothing matches. */
    empty: string;
    /** Name of the choice in use, e.g. "Dark, current". */
    current: (name: string) => string;
  };
}

// Lower case without accents, so that "parametres" finds "Paramètres".
function plain(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/**
 * The entries whose label or group contains every word of the query, in their order.
 *
 * @param items - All entries.
 * @param query - What the user typed; capitals and accents do not matter.
 * @returns The matching entries.
 */
export function matchItems(items: readonly PaletteItem[], query: string): PaletteItem[] {
  const words = plain(query).split(/\s+/).filter(Boolean);
  return items.filter((item) => {
    const text = plain(`${item.group} ${item.label}`);
    return words.every((word) => text.includes(word));
  });
}

interface PaletteGroup {
  name: string;
  entries: { item: PaletteItem; position: number }[];
}

// Entries by group, in the order the groups first appear, with their position in the whole list.
function groupItems(items: readonly PaletteItem[]): PaletteGroup[] {
  const names = [...new Set(items.map((item) => item.group))];
  let position = 0;
  return names.map((name) => ({
    name,
    entries: items
      .filter((item) => item.group === name)
      .map((item) => ({ item, position: position++ })),
  }));
}

/**
 * Search field and list of everything the user can do, opened with Ctrl+K or Cmd+K. Arrow keys
 * move, Enter runs, Escape closes and gives the focus back.
 *
 * @param props - Open state, entries and texts.
 * @returns The dialog.
 */
export function CommandPalette({ open, onOpenChange, items, texts }: CommandPaletteProps) {
  // What had the focus before; a command may move the focus itself, so it is kept outside.
  const focusedBefore = useRef<Element | null>(null);
  return (
    <Primitive.Root open={open} onOpenChange={onOpenChange}>
      <Primitive.Portal>
        <Primitive.Overlay className="fixed inset-0 z-(--layer-overlay) animate-fade-in bg-overlay" />
        <Primitive.Content
          aria-describedby={undefined}
          onOpenAutoFocus={() => {
            focusedBefore.current = document.activeElement;
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            // Not when the command has moved the focus, e.g. to a new page.
            const free =
              document.activeElement === null || document.activeElement === document.body;
            if (
              free &&
              focusedBefore.current instanceof HTMLElement &&
              focusedBefore.current.isConnected
            ) {
              focusedBefore.current.focus();
            }
          }}
          className={
            "fixed top-[12dvh] left-1/2 z-(--layer-dialog) flex max-h-[min(32rem,76dvh)] " +
            "w-[calc(100vw-2rem)] max-w-xl -translate-x-1/2 animate-pop-in flex-col " +
            "overflow-hidden rounded-lg border border-border bg-surface text-surface-foreground " +
            "shadow-panel"
          }
        >
          <Primitive.Title className="sr-only">{texts.title}</Primitive.Title>
          <PaletteBody
            items={items}
            texts={texts}
            onRun={(item) => {
              onOpenChange(false);
              item.run();
            }}
          />
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}

// Mounted only while open, so every opening starts with an empty search.
function PaletteBody({
  items,
  texts,
  onRun,
}: Pick<CommandPaletteProps, "items" | "texts"> & { onRun: (item: PaletteItem) => void }) {
  const id = useId();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const list = useRef<HTMLDivElement>(null);
  const groups = groupItems(matchItems(items, query));
  const found = groups.flatMap((group) => group.entries.map((entry) => entry.item));
  const index = Math.min(active, Math.max(found.length - 1, 0));
  const optionId = (position: number) => `${id}-option-${String(position)}`;

  useEffect(() => {
    list.current?.querySelector("[aria-selected=true]")?.scrollIntoView({ block: "nearest" });
  }, [index, query]);

  const onKeyDown = (event: KeyboardEvent) => {
    const count = found.length;
    const moves: Partial<Record<string, number>> = {
      ArrowDown: (index + 1) % Math.max(count, 1),
      ArrowUp: (index - 1 + count) % Math.max(count, 1),
    };
    const next = moves[event.key];
    if (next !== undefined) {
      event.preventDefault();
      setActive(next);
      return;
    }
    const chosen = found[index];
    // isComposing: Enter that confirms an input method's text is not a choice.
    if (event.key === "Enter" && !event.nativeEvent.isComposing && chosen !== undefined) {
      event.preventDefault();
      onRun(chosen);
    }
  };

  return (
    <>
      <div className="flex items-center gap-3 border-b border-border px-4">
        <Search aria-hidden="true" className="size-5 shrink-0 text-muted-foreground" />
        <input
          // The dialog moves the focus to its first control: this one.
          role="combobox"
          aria-expanded="true"
          aria-controls={`${id}-list`}
          aria-activedescendant={found.length > 0 ? optionId(index) : undefined}
          aria-autocomplete="list"
          aria-label={texts.search}
          placeholder={texts.search}
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setActive(0);
          }}
          onKeyDown={onKeyDown}
          className="h-14 w-full bg-transparent text-base outline-none placeholder:text-muted-foreground"
        />
      </div>
      <div
        ref={list}
        id={`${id}-list`}
        role="listbox"
        aria-label={texts.title}
        // Scrollable without a focusable child; the options are reached with the arrow keys.
        tabIndex={-1}
        className="overflow-y-auto p-2"
      >
        {groups.map(({ name, entries }) => (
          <div key={name} role="group" aria-label={name}>
            <p
              aria-hidden="true"
              className="px-3 pt-3 pb-1 text-xs font-medium text-muted-foreground"
            >
              {name}
            </p>
            {entries.map(({ item, position }) => (
              <div
                key={item.id}
                id={optionId(position)}
                role="option"
                aria-selected={position === index}
                // The group is part of the name: "Theme: Dark" says more than "Dark".
                aria-label={`${name}: ${item.current ? texts.current(item.label) : item.label}`}
                onPointerMove={() => {
                  setActive(position);
                }}
                onClick={() => {
                  onRun(item);
                }}
                className={cn(
                  "flex min-h-11 cursor-pointer items-center justify-between gap-4 rounded-md px-3 text-sm",
                  position === index && "bg-accent text-accent-foreground outline outline-input",
                )}
              >
                {item.label}
                {item.current && <Check aria-hidden="true" className="size-4 shrink-0" />}
                {item.shortcut !== undefined && (
                  <kbd className="rounded-sm border border-border bg-surface px-1.5 py-0.5 font-sans text-xs text-muted-foreground">
                    {item.shortcut}
                  </kbd>
                )}
              </div>
            ))}
          </div>
        ))}
      </div>
      <p role="status" className={cn("text-sm text-muted-foreground", found.length === 0 && "p-6")}>
        {found.length === 0 ? texts.empty : ""}
      </p>
    </>
  );
}
