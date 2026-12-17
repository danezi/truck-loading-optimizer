import { Popover as Primitive } from "radix-ui";
import type { ReactElement, ReactNode } from "react";

/** Props of {@link Popover}. */
export interface PopoverProps {
  /** The button that opens and closes it. */
  trigger: ReactElement;
  /** Name for screen readers. */
  label: string;
  /** Controls in it. */
  children: ReactNode;
}

/**
 * A few settings next to their button. The page behind stays in use, so their effect is seen at
 * once. Escape or a press outside closes it and gives the focus back.
 *
 * @param props - Button, name and controls.
 * @returns The button with its popover.
 */
export function Popover({ trigger, label, children }: PopoverProps) {
  return (
    <Primitive.Root>
      <Primitive.Trigger asChild>{trigger}</Primitive.Trigger>
      <Primitive.Portal>
        <Primitive.Content
          side="top"
          align="end"
          sideOffset={8}
          collisionPadding={8}
          aria-label={label}
          className="z-(--layer-overlay) w-80 max-w-[calc(100vw-1rem)] animate-fade-in space-y-3 rounded-lg bg-surface p-4 text-surface-foreground shadow-panel outline-none"
        >
          {children}
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}
