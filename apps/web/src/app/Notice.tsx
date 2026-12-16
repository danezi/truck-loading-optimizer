import { ShieldAlert } from "lucide-react";
import { useTranslation } from "react-i18next";

/**
 * The decision-support notice of every screen (CLAUDE.md 2.8, AR-07).
 *
 * @returns The notice as the page's footer.
 */
export function Notice() {
  const { t } = useTranslation();
  return (
    <footer className="shrink-0">
      <p className="mx-auto flex w-fit items-start gap-2 text-sm text-foreground">
        <ShieldAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-warning" />
        {t("app.notice")}
      </p>
    </footer>
  );
}
