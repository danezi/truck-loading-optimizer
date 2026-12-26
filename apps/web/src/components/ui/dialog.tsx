import { X } from "lucide-react";
import { Dialog as Primitive } from "radix-ui";
import { useRef, type ReactElement, type ReactNode } from "react";

import { cn } from "../../lib/utils";

/** Props of {@link Dialog}. */
export interface DialogProps {
  /** The button that opens the dialog; leave it out when `open` is controlled. */
  trigger?: ReactElement;
  /** Whether the dialog is open (controlled use). */
  open?: boolean;
  /** Called when the dialog opens or closes. */
  onOpenChange?: (open: boolean) => void;
  /** `lg` for a form with fields side by side. */
  size?: "md" | "lg";
  /** Gets the focus on closing when the control that had it before is gone. */
  returnFocus?: () => HTMLElement | null;
  /** CSS selector of the control that gets the focus first; the first control by default. */
  initialFocus?: string;
  /** Title: the question or the task. */
  title: string;
  /** Consequence or instruction, read out with the title. */
  description: string;
  /** Translated name of the close button. */
  closeLabel: string;
  /** Content between the description and the actions. */
  children?: ReactNode;
  /** The buttons; wrap the cancelling one in {@link DialogClose}. */
  actions?: ReactNode;
  /**
   * `false`: neither Escape, a click beside it nor a close cross closes it, only its own buttons;
   * for content that is lost for good once closed, e.g. a secret shown once.
   */
  dismissible?: boolean;
}

/** Closes the dialog around it when its child button is pressed (use with `asChild`). */
export const DialogClose = Primitive.Close;

/**
 * A modal dialog. Focus stays inside, Escape closes it and focus returns to
 * where it was before, also without a trigger (opened by a shortcut or a click in the 3D view).
 * Title and actions stay in view while a long content scrolls; on a phone a large one (`lg`) fills
 * the screen.
 *
 * @param props - Texts, content and open state.
 * @returns The dialog and its trigger.
 */
export function Dialog(props: DialogProps) {
  const { trigger, open, onOpenChange, title, description, closeLabel, children, actions } = props;
  const { size = "md", initialFocus, returnFocus, dismissible = true } = props;
  const keepOpen = dismissible
    ? {}
    : {
        onEscapeKeyDown: (event: Event) => {
          event.preventDefault();
        },
        onInteractOutside: (event: Event) => {
          event.preventDefault();
        },
      };
  const content = useRef<HTMLDivElement>(null);
  const focusedBefore = useRef<Element | null>(null);
  return (
    <Primitive.Root
      {...(open === undefined ? {} : { open })}
      {...(onOpenChange ? { onOpenChange } : {})}
    >
      {trigger && <Primitive.Trigger asChild>{trigger}</Primitive.Trigger>}
      <Primitive.Portal>
        <Primitive.Overlay className="fixed inset-0 z-(--layer-overlay) animate-fade-in bg-overlay" />
        <Primitive.Content
          ref={content}
          {...keepOpen}
          onOpenAutoFocus={(event) => {
            focusedBefore.current = document.activeElement;
            const first = initialFocus && content.current?.querySelector(initialFocus);
            if (first instanceof HTMLElement) {
              event.preventDefault();
              first.focus();
            }
          }}
          onCloseAutoFocus={(event) => {
            // Radix returns the focus to the trigger; without one it would be lost.
            const before = focusedBefore.current;
            const gone = before === document.body || before?.isConnected !== true;
            const target = gone ? returnFocus?.() : before;
            if (!trigger && target instanceof HTMLElement) {
              event.preventDefault();
              target.focus();
            }
          }}
          className={cn(
            "fixed top-1/2 left-1/2 z-(--layer-dialog) max-h-[calc(100dvh-2rem)] " +
              "w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 animate-pop-in " +
              "flex flex-col overflow-hidden rounded-lg border border-border bg-surface " +
              "text-surface-foreground shadow-md",
            size === "lg"
              ? "max-w-3xl max-sm:inset-0 max-sm:h-dvh max-sm:max-h-none max-sm:w-full max-sm:translate-0 max-sm:rounded-none max-sm:border-0"
              : "max-w-lg",
          )}
        >
          <div
            className={cn(
              "space-y-2 p-6",
              dismissible && "pr-16",
              children ? "pb-4" : actions && "pb-0",
            )}
          >
            <Primitive.Title className="text-lg font-semibold">{title}</Primitive.Title>
            <Primitive.Description className="text-sm text-muted-foreground">
              {description}
            </Primitive.Description>
          </div>
          {children && (
            <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-6 pt-1 pb-6">
              {children}
            </div>
          )}
          {actions && (
            <div
              className={cn(
                "flex flex-wrap justify-end gap-3 px-6 py-4",
                children && "border-t border-border",
              )}
            >
              {actions}
            </div>
          )}
          {dismissible && (
            <Primitive.Close
              aria-label={closeLabel}
              className="focus-ring absolute top-3 right-3 grid size-11 place-items-center rounded-md text-muted-foreground hover:bg-accent hover:text-accent-foreground active:bg-accent"
            >
              <X aria-hidden="true" className="size-5" />
            </Primitive.Close>
          )}
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}
