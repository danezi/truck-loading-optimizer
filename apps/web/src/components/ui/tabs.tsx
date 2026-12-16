import { Tabs as Primitive } from "radix-ui";
import type { ReactNode } from "react";

/** One tab of {@link Tabs}. */
export interface TabItem {
  /** Unique value. */
  value: string;
  /** Visible label. */
  label: string;
  /** The panel. */
  content: ReactNode;
}

/** Props of {@link Tabs}. */
export interface TabsProps {
  /** Name of the tab list for screen readers. */
  label: string;
  /** The tabs; the first one is open at the start. */
  items: readonly [TabItem, ...TabItem[]];
  /** The open tab (controlled use); leave it out to let the tabs remember it themselves. */
  value?: string;
  /** Called with the tab the user opens. */
  onValueChange?: (value: string) => void;
}

/**
 * Switches between views of the same thing. Arrow keys move between the tabs.
 *
 * @param props - Name and tabs.
 * @returns The tab list and the open panel.
 */
export function Tabs({ label, items, value, onValueChange }: TabsProps) {
  return (
    <Primitive.Root
      {...(value === undefined ? { defaultValue: items[0].value } : { value })}
      {...(onValueChange ? { onValueChange } : {})}
    >
      <Primitive.List
        aria-label={label}
        className="flex gap-1 overflow-x-auto border-b border-border"
      >
        {items.map((item) => (
          <Primitive.Trigger
            key={item.value}
            value={item.value}
            className={
              "h-11 shrink-0 border-b-2 border-transparent px-3 text-sm font-medium " +
              "text-muted-foreground transition-colors duration-[var(--duration-fast)] ease-standard " +
              "hover:text-foreground active:text-foreground data-[state=active]:border-primary " +
              "data-[state=active]:text-foreground " +
              // Inside the list, which clips an outer ring when it scrolls.
              "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
            }
          >
            {item.label}
          </Primitive.Trigger>
        ))}
      </Primitive.List>
      {items.map((item) => (
        <Primitive.Content
          key={item.value}
          value={item.value}
          className="focus-ring rounded-md py-4"
        >
          {item.content}
        </Primitive.Content>
      ))}
    </Primitive.Root>
  );
}
