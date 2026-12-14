import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { usePageTitle } from "../app/usePageTitle";
import { Button } from "../components/ui/button";

/**
 * Shown for an unknown address.
 *
 * @returns The page with a way back.
 */
export function NotFoundPage() {
  const { t } = useTranslation();
  usePageTitle(t("notFound.title"));
  return (
    <section aria-labelledby="not-found-title" className="space-y-4">
      <h1 id="not-found-title" className="text-2xl font-semibold tracking-tight">
        {t("notFound.title")}
      </h1>
      <p className="text-muted-foreground">{t("notFound.body")}</p>
      <Button asChild variant="secondary">
        <Link to="/">{t("notFound.back")}</Link>
      </Button>
    </section>
  );
}
