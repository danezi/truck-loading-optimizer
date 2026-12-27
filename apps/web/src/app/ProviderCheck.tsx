import { ArrowRight } from "lucide-react";
import { useEffect, useId, useRef } from "react";
import { Trans, useTranslation } from "react-i18next";

import { Button } from "../components/ui/button";
import { TONES } from "../components/ui/tone";
import { cn } from "../lib/utils";
import { leaveTo } from "./leave";
import { PENDING_MS } from "./sso";

/** A started company sign-in, waiting for the person to check the provider's address. */
export interface ProviderTarget {
  /** The provider's authorization address. */
  url: string;
  /** Its host, as the person checks it (`xn--` for international names). */
  host: string;
  /** When the sign-in was started (ms since 1970). */
  startedAt: number;
}

/** Props of {@link ProviderCheck}. */
export interface ProviderCheckProps {
  /** The started sign-in. */
  target: ProviderTarget;
  /** Called just before the browser leaves for the provider. */
  onLeave?: () => void;
  /** The person cancelled (button or Escape). */
  onCancel: () => void;
  /** The started sign-in is too old to complete: start a new one. */
  onExpired: () => void;
}

/**
 * Shows the identity provider's host before the browser leaves (T34, ADR-0054).
 *
 * A company's administrator chooses the provider, so the person checks that this is the address
 * their company uses. The focus goes to the address, not to Continue: a screen reader reads it
 * first, and a repeated Enter cannot leave the app unseen. Escape cancels.
 *
 * @param props - See {@link ProviderCheckProps}.
 * @returns The check with Continue and Cancel.
 */
export function ProviderCheck({ target, onLeave, onCancel, onExpired }: ProviderCheckProps) {
  const { t } = useTranslation();
  const heading = useRef<HTMLParagraphElement>(null);
  const bodyId = useId();
  const { icon: Icon, text, border } = TONES.info;
  useEffect(() => {
    heading.current?.focus();
  }, [target]);
  return (
    <div
      role="group"
      aria-describedby={bodyId}
      className={cn("flex items-start gap-3 rounded-lg border border-l-4 bg-surface p-4", border)}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          onCancel();
        }
      }}
    >
      <Icon aria-hidden="true" className={cn("mt-0.5 size-5 shrink-0", text)} />
      <div className="min-w-0 flex-1 space-y-1 text-sm">
        <p ref={heading} tabIndex={-1} className="font-medium outline-none">
          <Trans
            i18nKey="signIn.ssoLeaving"
            values={{ host: target.host }}
            components={{
              host: <span className="break-all font-mono font-semibold text-foreground" />,
            }}
          />
        </p>
        <p id={bodyId} className="text-muted-foreground">
          {t("signIn.ssoLeavingBody")}
        </p>
        <div className="flex flex-wrap gap-2 pt-2">
          <Button
            type="button"
            onClick={() => {
              // The API forgets a started sign-in after 10 minutes: start a fresh one.
              if (Date.now() - target.startedAt > PENDING_MS) {
                onExpired();
                return;
              }
              onLeave?.();
              leaveTo(target.url);
            }}
          >
            {t("signIn.ssoContinue")}
            <ArrowRight aria-hidden="true" />
          </Button>
          <Button type="button" variant="ghost" onClick={onCancel}>
            {t("signIn.ssoCancel")}
          </Button>
        </div>
      </div>
    </div>
  );
}
