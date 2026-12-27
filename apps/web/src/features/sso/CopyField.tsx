import { Check, Copy } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/button";

/** How long the button says "Copied" (ms), as in the secret dialog. */
const COPIED_MS = 2000;

/** Props of {@link CopyField}. */
export interface CopyFieldProps {
  /** What the value is, e.g. "Redirect URI". */
  label: string;
  /** The value: a public address, never a secret. */
  value: string;
}

/**
 * A value to register elsewhere, read-only, with a copy button (IN-10).
 *
 * As in the secret dialog: the outcome is said in a status line beside the button, and without a
 * clipboard (an insecure origin, a refused permission) the text is selected for a copy by hand.
 *
 * @param props - Label and value.
 * @returns The field.
 */
export function CopyField({ label, value }: CopyFieldProps) {
  const { t } = useTranslation();
  const id = useId();
  const field = useRef<HTMLInputElement>(null);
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
    try {
      await navigator.clipboard.writeText(value);
      setCopied("yes");
    } catch {
      field.current?.select();
      setCopied("no");
    }
  };
  return (
    <div className="space-y-2">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start">
        <input
          ref={field}
          id={id}
          readOnly
          value={value}
          spellCheck={false}
          autoComplete="off"
          onFocus={(event) => {
            event.currentTarget.select();
          }}
          className="form-control min-w-0 flex-1 font-mono text-sm"
        />
        <Button
          type="button"
          variant="secondary"
          className="max-sm:w-full"
          aria-label={t("ssoSettings.copy", { what: label })}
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
  );
}
