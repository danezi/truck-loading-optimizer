import { Check, Copy } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { Dialog, DialogClose } from "../../components/ui/dialog";

/** A secret the server shows only once: an API key or a webhook secret. */
export interface ShownSecret {
  /** Title of the dialog, e.g. "Key for SAP ERP created". */
  title: string;
  /** What to do with it, e.g. where to put it. */
  description: string;
  /** Label of the secret. */
  label: string;
  /** The secret. */
  value: string;
}

/** Props of {@link SecretDialog}. */
export interface SecretDialogProps {
  /** The secret, or `null` while there is none to show. */
  secret: ShownSecret | null;
  /** Forgets the secret; the dialog closes. */
  onClose: () => void;
  /** Gets the focus on closing, since the button that led here may be gone. */
  returnFocus?: () => HTMLElement | null;
}

/** How long the copy button says "Copied" (ms). */
const COPIED_MS = 2000;

/**
 * Shows a secret once, with a way to copy it (IN-01, SE-05).
 *
 * The secret is not stored anywhere: closing the dialog forgets it, and the server cannot show it
 * again. So only its own button closes it, never Escape or a click beside it: after a rotation the
 * old secret may already have stopped. The text is read-only, wraps in full and is selected on
 * focus, so it can be checked and copied by hand where the clipboard is not available (an insecure
 * origin, a refused permission). Password managers are asked not to offer to keep it.
 *
 * @param props - The secret and how to close.
 * @returns The dialog.
 */
export function SecretDialog({ secret, onClose, returnFocus }: SecretDialogProps) {
  const { t } = useTranslation();
  const id = useId();
  const field = useRef<HTMLTextAreaElement>(null);
  const [copied, setCopied] = useState<"yes" | "no" | null>(null);
  useEffect(() => {
    if (copied !== "yes") {
      return;
    }
    const timer = setTimeout(() => {
      setCopied(null);
    }, COPIED_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [copied]);
  const copy = async () => {
    if (secret === null) {
      return;
    }
    try {
      await navigator.clipboard.writeText(secret.value);
      setCopied("yes");
    } catch {
      // No clipboard here: the text is selected for a copy by hand, and the note says so.
      field.current?.select();
      setCopied("no");
    }
  };
  return (
    <Dialog
      open={secret !== null}
      dismissible={false}
      onOpenChange={(open) => {
        if (!open) {
          setCopied(null);
          onClose();
        }
      }}
      {...(returnFocus ? { returnFocus } : {})}
      initialFocus={`#${CSS.escape(id)}`}
      title={secret?.title ?? ""}
      description={secret?.description ?? ""}
      closeLabel={t("form.close")}
      actions={
        <DialogClose asChild>
          <Button>{t("integrations.secretDone")}</Button>
        </DialogClose>
      }
    >
      <Alert tone="warning" title={t("integrations.secretOnce")}>
        {t("integrations.clipboardNote")}
      </Alert>
      <div className="space-y-2">
        <label htmlFor={id} className="block text-sm font-medium">
          {secret?.label}
        </label>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start">
          <textarea
            ref={field}
            id={id}
            readOnly
            rows={2}
            value={secret?.value ?? ""}
            spellCheck={false}
            autoComplete="off"
            data-1p-ignore="true"
            data-lpignore="true"
            onFocus={(event) => {
              event.currentTarget.select();
            }}
            className="form-control h-auto min-w-0 flex-1 resize-none py-2 font-mono text-sm break-all"
          />
          <Button
            variant="secondary"
            className="max-sm:w-full"
            onClick={() => {
              void copy();
            }}
          >
            {copied === "yes" ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
            {copied === "yes" ? t("integrations.copiedShort") : t("integrations.copy")}
          </Button>
        </div>
        <p role="status" className="text-sm text-muted-foreground">
          {copied === "yes"
            ? t("integrations.copied")
            : copied === "no"
              ? t("integrations.copyByHand")
              : ""}
        </p>
      </div>
    </Dialog>
  );
}
