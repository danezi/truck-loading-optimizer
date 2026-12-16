import { Tooltip as Primitive } from "radix-ui";
import type { ReactElement } from "react";

/** Props of {@link Tooltip}. */
export interface TooltipProps {
  /** Short explanation. */
  text: string;
  /** Shown from the start (stories and tests). */
  defaultOpen?: boolean;
  /** The focusable element it explains. */
  children: ReactElement;
}

/**
 * Extra explanation on hover and keyboard focus. Touch screens have no hover, so never put
 * anything here that the user needs to work safely.
 *
 * @param props - Text and the element it explains.
 * @returns The element with its tooltip.
 */
export function Tooltip({ text, defaultOpen = false, children }: TooltipProps) {
  return (
    <Primitive.Provider delayDuration={300}>
      <Primitive.Root defaultOpen={defaultOpen}>
        <Primitive.Trigger asChild>{children}</Primitive.Trigger>
        <Primitive.Portal>
          <Primitive.Content
            sideOffset={8}
            collisionPadding={8}
            className="z-(--layer-tooltip) max-w-xs animate-fade-in rounded-md bg-foreground px-3 py-2 text-sm text-background shadow-md"
          >
            {text}
          </Primitive.Content>
        </Primitive.Portal>
      </Primitive.Root>
    </Primitive.Provider>
  );
}
