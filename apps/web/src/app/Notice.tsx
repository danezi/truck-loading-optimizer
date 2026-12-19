import { ShieldAlert } from "lucide-react";
import { useTranslation } from "react-i18next";

/** Props of {@link Notice}. */
export interface NoticeProps {
  /**
   * The rental flow for private users (LO-06): they load and drive themselves, so the notice
   * names them as responsible instead of a trained person they do not have.
   */
  rental?: boolean;
}

/**
 * The decision-support notice of every screen (CLAUDE.md 2.8, AR-07).
 *
 * @param props - Which audience the notice speaks to.
 * @returns The notice as the page's footer.
 */
export function Notice({ rental = false }: NoticeProps) {
  const { t } = useTranslation();
  return (
    <footer className="shrink-0">
      <p className="mx-auto flex w-fit items-start gap-2 text-sm text-foreground">
        <ShieldAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-warning" />
        {rental ? t("rental.notice") : t("app.notice")}
      </p>
    </footer>
  );
}
