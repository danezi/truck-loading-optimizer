import { ShieldAlert } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { useSession } from "../../app/context";
import { Page } from "../../components/page";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { Tabs } from "../../components/ui/tabs";
import { mayManageIntegrations } from "../../lib/permissions";
import { ApiKeys } from "./ApiKeys";
import { Webhooks } from "./Webhooks";

/** Address of the integrations page. */
export const INTEGRATIONS_PATH = "/settings/integrations";

const TABS = ["keys", "webhooks"] as const;
type Tab = (typeof TABS)[number];

/**
 * API keys and webhooks of the company, for its administrators (IN-01, ADR-0051, ADR-0053).
 *
 * The open tab is part of the address (`?tab=webhooks`), so that the way back from a webhook and a
 * link from the documentation lead to it.
 *
 * @returns The page.
 */
export function IntegrationsPage() {
  const { t } = useTranslation();
  const allowed = useSession((s) => mayManageIntegrations(s.account));
  const [search, setSearch] = useSearchParams();
  const tab: Tab = search.get("tab") === "webhooks" ? "webhooks" : "keys";
  return (
    <Page title={t("integrations.title")} back={{ to: "/settings", label: t("settings.title") }}>
      {allowed ? (
        <>
          <p className="max-w-prose text-sm text-muted-foreground">{t("integrations.intro")}</p>
          <Tabs
            label={t("integrations.title")}
            value={tab}
            onValueChange={(value) => {
              const next = TABS.find((candidate) => candidate === value) ?? "keys";
              setSearch(next === "keys" ? {} : { tab: next }, { replace: true });
            }}
            items={[
              { value: "keys", label: t("integrations.keys.title"), content: <ApiKeys /> },
              { value: "webhooks", label: t("integrations.hooks.title"), content: <Webhooks /> },
            ]}
          />
        </>
      ) : (
        <AdminsOnly />
      )}
    </Page>
  );
}

/**
 * Said to a user who may not manage integrations; the server would refuse them anyway.
 *
 * @returns The note.
 */
export function AdminsOnly() {
  const { t } = useTranslation();
  return (
    <EmptyState
      icon={ShieldAlert}
      title={t("integrations.adminsOnlyTitle")}
      body={t("integrations.adminsOnlyBody")}
      action={
        <Button asChild variant="secondary">
          <Link to="/settings">{t("integrations.backToSettings")}</Link>
        </Button>
      }
    />
  );
}
