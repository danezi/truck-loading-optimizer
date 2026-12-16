import { Tooltip as Primitive } from "radix-ui";
import type { ReactElement, ReactNode } from "react";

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
 * Shared by every tooltip of the app: after the first one, the next opens without a delay.
 *
 * @param props - The app.
 * @returns The provider.
 */
export function TooltipProvider({ children }: { children: ReactNode }) {
  return <Primitive.Provider delayDuration={300}>{children}</Primitive.Provider>;
}

/**
 * Extra explanation on hover and keyboard focus. Touch screens have no hover, so never put
 * anything here that the user needs to work safely. Needs a {@link TooltipProvider} above it.
 *
 * @param props - Text and the element it explains.
 * @returns The element with its tooltip.
 */
export function Tooltip({ text, defaultOpen = false, children }: TooltipProps) {
  return (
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
  );
}
