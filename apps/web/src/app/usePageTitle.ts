import { useEffect } from "react";
import { useTranslation } from "react-i18next";

/**
 * Name the browser tab after the page (WCAG 2.4.2), e.g. "Settings · Truck Loading Optimizer".
 *
 * @param title - The translated page title.
 */
export function usePageTitle(title: string): void {
  const { t } = useTranslation();
  const app = t("app.name");
  useEffect(() => {
    document.title = `${title} · ${app}`;
  }, [title, app]);
}
