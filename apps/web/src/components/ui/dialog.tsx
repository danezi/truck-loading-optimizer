import { X } from "lucide-react";
import { Dialog as Primitive } from "radix-ui";
import { useRef, type ReactElement, type ReactNode } from "react";

/** Props of {@link Dialog}. */
export interface DialogProps {
  /** The button that opens the dialog; leave it out when `open` is controlled. */
  trigger?: ReactElement;
  /** Whether the dialog is open (controlled use). */
  open?: boolean;
  /** Called when the dialog opens or closes. */
  onOpenChange?: (open: boolean) => void;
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
}

/** Closes the dialog around it when its child button is pressed (use with `asChild`). */
export const DialogClose = Primitive.Close;

/**
 * A modal dialog. Focus stays inside, Escape closes it and focus returns to
 * where it was before, also without a trigger (opened by a shortcut or a click in the 3D view).
 *
 * @param props - Texts, content and open state.
 * @returns The dialog and its trigger.
 */
export function Dialog(props: DialogProps) {
  const { trigger, open, onOpenChange, title, description, closeLabel, children, actions } = props;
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
          onOpenAutoFocus={() => {
            focusedBefore.current = document.activeElement;
          }}
          onCloseAutoFocus={(event) => {
            // Radix returns the focus to the trigger; without one it would be lost.
            if (!trigger && focusedBefore.current instanceof HTMLElement) {
              event.preventDefault();
              focusedBefore.current.focus();
            }
          }}
          className={
            "fixed top-1/2 left-1/2 z-(--layer-dialog) max-h-[calc(100dvh-2rem)] " +
            "w-[calc(100vw-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 animate-pop-in " +
            "flex flex-col gap-4 overflow-y-auto rounded-lg border border-border bg-surface p-6 " +
            "text-surface-foreground shadow-md"
          }
        >
          <div className="space-y-2 pr-10">
            <Primitive.Title className="text-lg font-semibold">{title}</Primitive.Title>
            <Primitive.Description className="text-sm text-muted-foreground">
              {description}
            </Primitive.Description>
          </div>
          {children}
          {actions && <div className="flex flex-wrap justify-end gap-3">{actions}</div>}
          <Primitive.Close
            aria-label={closeLabel}
            className="focus-ring absolute top-3 right-3 grid size-11 place-items-center rounded-md text-muted-foreground hover:bg-accent hover:text-accent-foreground active:bg-accent"
          >
            <X aria-hidden="true" className="size-5" />
          </Primitive.Close>
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}
