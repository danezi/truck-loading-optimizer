import { useMutation, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, SearchX, Send } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { answered } from "../../api/problem";
import { usePreferences, useServices, useSession } from "../../app/context";
import { LoadedContent, Page, rowListClass } from "../../components/page";
import { Alert } from "../../components/ui/alert";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { EmptyState } from "../../components/ui/empty-state";
import { formatDateTime } from "../../lib/dates";
import { mayManageIntegrations } from "../../lib/permissions";
import { ActionProblem } from "./ActionProblem";
import { AdminsOnly, INTEGRATIONS_PATH } from "./IntegrationsPage";
import {
  DELIVERIES_SHOWN,
  useDeliveries,
  useWebhooks,
  WEBHOOKS_KEY,
  webhooksOff,
  type Delivery,
  type Webhook,
} from "./queries";
import { DELIVERY_TONES, deliveryState, isKnownError } from "./status";
import { DisableWebhook, eventKey, NotConfigured, RotateSecret } from "./Webhooks";

/**
 * One webhook: its address and events, its secret, and its delivery log with a way to send an
 * event again (IN-01, ADR-0053).
 *
 * @returns The page.
 */
export function WebhookPage() {
  const { webhookId = "" } = useParams();
  const { t } = useTranslation();
  const allowed = useSession((s) => mayManageIntegrations(s.account));
  const back = { to: `${INTEGRATIONS_PATH}?tab=webhooks`, label: t("integrations.title") };
  if (!allowed) {
    return (
      <Page title={t("integrations.title")} back={back}>
        <AdminsOnly />
      </Page>
    );
  }
  return <AllowedWebhookPage id={webhookId} back={back} />;
}

function AllowedWebhookPage({ id, back }: { id: string; back: { to: string; label: string } }) {
  const { t } = useTranslation();
  const loaded = useWebhooks();
  const hook = loaded.data?.find((candidate) => candidate.id === id);
  if (webhooksOff(loaded.error)) {
    return (
      <Page title={t("integrations.hooks.one")} back={back}>
        <NotConfigured />
      </Page>
    );
  }
  if (hook === undefined) {
    return (
      <Page title={t("integrations.hooks.one")} back={back}>
        {loaded.data === undefined ? (
          <LoadedContent loaded={loaded}>{() => null}</LoadedContent>
        ) : (
          // Asking again cannot help: the webhook is not the company's, or never was.
          <EmptyState
            icon={SearchX}
            title={t("integrations.hooks.unknownTitle")}
            body={t("integrations.hooks.unknownBody")}
            action={
              <Button asChild variant="secondary">
                <Link to={back.to}>{t("integrations.hooks.backToList")}</Link>
              </Button>
            }
          />
        )}
      </Page>
    );
  }
  return (
    <Page
      title={hook.label}
      back={back}
      actions={
        hook.active && (
          <>
            <RotateSecret hook={hook} />
            <DisableWebhook hook={hook} />
          </>
        )
      }
    >
      <WebhookDetails hook={hook} />
      <DeliveryLog hook={hook} />
    </Page>
  );
}

function WebhookDetails({ hook }: { hook: Webhook }) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const rows: [string, ReactNode][] = [
    [
      t("integrations.hooks.state"),
      <Badge key="state" tone={hook.active ? "success" : "neutral"}>
        {t(hook.active ? "integrations.hooks.active" : "integrations.hooks.disabled")}
      </Badge>,
    ],
    [
      t("integrations.hooks.url"),
      <span key="url" className="font-mono break-all">
        {hook.url}
      </span>,
    ],
    [
      t("integrations.hooks.events"),
      hook.events.map((event) => t(`integrations.event.${eventKey(event)}`)).join(", "),
    ],
    [t("integrations.hooks.secretVersion"), String(hook.secret_version)],
    [t("integrations.hooks.createdAt"), formatDateTime(hook.created_at, language)],
  ];
  return (
    <Card className="shadow-panel">
      {!hook.active && (
        <div className="mb-4">
          <Alert tone="info" title={t("integrations.hooks.disabledNote")} />
        </div>
      )}
      <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-[max-content_1fr]">
        {rows.map(([term, value]) => (
          <div key={term} className="contents">
            <dt className="text-muted-foreground">{term}</dt>
            <dd className="min-w-0">{value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

/** How long the note "queued again" stays (ms). */
const RESENT_NOTE_MS = 6000;

function DeliveryLog({ hook }: { hook: Webhook }) {
  const { t } = useTranslation();
  const { api } = useServices();
  const queryClient = useQueryClient();
  const loaded = useDeliveries(hook.id);
  const [resent, setResent] = useState(false);
  useEffect(() => {
    if (!resent) {
      return;
    }
    const timer = setTimeout(() => {
      setResent(false);
    }, RESENT_NOTE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [resent]);
  const resend = useMutation({
    mutationFn: async (delivery: Delivery) => {
      const params = { path: { delivery_id: delivery.id } };
      answered(await api.POST("/v1/webhooks/deliveries/{delivery_id}/resend", { params }));
      await queryClient.invalidateQueries({ queryKey: [...WEBHOOKS_KEY, hook.id] });
    },
    onMutate: () => {
      setResent(false);
    },
    onSuccess: () => {
      setResent(true);
    },
  });
  const rowProps = {
    canResend: hook.active,
    resending: resend.isPending ? resend.variables.id : null,
    onResend: (delivery: Delivery) => {
      resend.mutate(delivery);
    },
  };
  return (
    <section aria-labelledby="delivery-log" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <h2 id="delivery-log" className="text-lg font-semibold">
            {t("integrations.log.title")}
          </h2>
          <p className="max-w-prose text-sm text-muted-foreground">
            {t("integrations.log.intro", { count: DELIVERIES_SHOWN })}
          </p>
        </div>
        <Button variant="secondary" onClick={loaded.retry} loading={loaded.retrying}>
          <RefreshCw aria-hidden="true" />
          {t("integrations.log.refresh")}
        </Button>
      </div>
      <div role="status">
        {resent && <Alert tone="success" title={t("integrations.log.resent")} />}
      </div>
      <ActionProblem error={resend.error} />
      <LoadedContent loaded={loaded}>
        {(deliveries) =>
          deliveries.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t("integrations.log.empty")}</p>
          ) : (
            <>
              {/* A phone has no room for six columns: one card per delivery instead. */}
              <ul className={`${rowListClass} sm:hidden`} aria-labelledby="delivery-log">
                {deliveries.map((delivery) => (
                  <li key={delivery.id}>
                    <DeliveryCard delivery={delivery} {...rowProps} />
                  </li>
                ))}
              </ul>
              <DeliveryTable deliveries={deliveries} {...rowProps} />
            </>
          )
        }
      </LoadedContent>
    </section>
  );
}

interface DeliveryActionProps {
  canResend: boolean;
  resending: string | null;
  onResend: (delivery: Delivery) => void;
}

function ResendButton(props: DeliveryActionProps & { delivery: Delivery; wide?: boolean }) {
  const { delivery, canResend, resending, onResend, wide = false } = props;
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const state = deliveryState(delivery);
  if (!canResend || (state !== "delivered" && state !== "dead")) {
    return null;
  }
  return (
    <Button
      variant="secondary"
      className={wide ? "w-full" : undefined}
      // Which event: every row has the same visible label (WCAG 2.5.3 keeps it first).
      aria-label={t("integrations.log.resendOne", {
        event: t(`integrations.event.${eventKey(delivery.event_type)}`),
        date: formatDateTime(delivery.created_at, language),
      })}
      loading={resending === delivery.id}
      disabled={resending !== null && resending !== delivery.id}
      onClick={() => {
        onResend(delivery);
      }}
    >
      <Send aria-hidden="true" />
      {t("integrations.log.resend")}
    </Button>
  );
}

// The event's identifier matters only to match the receiver's TLO-Event-Id: its start is shown,
// the whole of it on hover and to screen readers.
function EventId({ id }: { id: string }) {
  return (
    <span title={id} className="block font-mono text-xs text-muted-foreground">
      <span aria-hidden="true">{id.slice(0, 8)}…</span>
      <span className="sr-only">{id}</span>
    </span>
  );
}

function DeliveryTime({ delivery }: { delivery: Delivery }) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const state = deliveryState(delivery);
  const after =
    state === "delivered" && delivery.delivered_at !== null
      ? t("integrations.log.deliveredAt", {
          date: formatDateTime(delivery.delivered_at, language),
        })
      : state === "queued" || state === "retrying"
        ? t("integrations.log.nextAt", {
            date: formatDateTime(delivery.next_attempt_at, language),
          })
        : "";
  return (
    <>
      <span className="block">{formatDateTime(delivery.created_at, language)}</span>
      {after !== "" && <span className="block text-muted-foreground">{after}</span>}
    </>
  );
}

function StateBadge({ delivery }: { delivery: Delivery }) {
  const { t } = useTranslation();
  const state = deliveryState(delivery);
  return <Badge tone={DELIVERY_TONES[state]}>{t(`integrations.deliveryState.${state}`)}</Badge>;
}

function DeliveryCard({ delivery, ...actions }: DeliveryActionProps & { delivery: Delivery }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-2 px-4 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">
          {t(`integrations.event.${eventKey(delivery.event_type)}`)}
        </span>
        <StateBadge delivery={delivery} />
      </div>
      <EventId id={delivery.event_id} />
      <p>
        <LastAnswer delivery={delivery} />
        {" · "}
        {t("integrations.log.attemptsCount", { count: delivery.attempts })}
      </p>
      <p className="tabular-nums">
        <DeliveryTime delivery={delivery} />
      </p>
      <ResendButton delivery={delivery} {...actions} wide />
    </div>
  );
}

function DeliveryTable({
  deliveries,
  ...actions
}: DeliveryActionProps & { deliveries: readonly Delivery[] }) {
  const { t } = useTranslation();
  const cell = "px-4 py-3 align-top";
  return (
    // Scrolls sideways where it is still too narrow; focusable so that the keyboard can too.
    <div
      role="region"
      aria-labelledby="delivery-log"
      tabIndex={0}
      className="focus-ring overflow-x-auto rounded-lg bg-surface text-surface-foreground shadow-panel max-sm:hidden"
    >
      <table className="w-full text-left text-sm">
        <thead className="border-b border-border text-muted-foreground">
          <tr>
            <th scope="col" className={cell}>
              {t("integrations.log.event")}
            </th>
            <th scope="col" className={cell}>
              {t("integrations.log.state")}
            </th>
            <th scope="col" className={cell}>
              {t("integrations.log.attempts")}
            </th>
            <th scope="col" className={cell}>
              {t("integrations.log.answer")}
            </th>
            <th scope="col" className={cell}>
              {t("integrations.log.when")}
            </th>
            <th scope="col" className={cell}>
              <span className="sr-only">{t("integrations.log.actions")}</span>
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {deliveries.map((delivery) => (
            <tr key={delivery.id}>
              <td className={cell}>
                <span className="block">
                  {t(`integrations.event.${eventKey(delivery.event_type)}`)}
                </span>
                <EventId id={delivery.event_id} />
              </td>
              <td className={cell}>
                <StateBadge delivery={delivery} />
              </td>
              <td className={`${cell} tabular-nums`}>{delivery.attempts}</td>
              <td className={cell}>
                <LastAnswer delivery={delivery} />
              </td>
              <td className={`${cell} tabular-nums`}>
                <DeliveryTime delivery={delivery} />
              </td>
              <td className={`${cell} text-right`}>
                <ResendButton delivery={delivery} {...actions} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LastAnswer({ delivery }: { delivery: Delivery }) {
  const { t } = useTranslation();
  const { last_status: status, last_error: error } = delivery;
  const parts: ReactNode[] = [];
  // The receiver's status is the clue its team needs: shown beside the reason, never instead.
  if (status !== null) {
    parts.push(
      <span key="status" className="tabular-nums">
        {t("integrations.log.http", { status })}
      </span>,
    );
  }
  if (error !== null) {
    parts.push(
      isKnownError(error) ? (
        <span key="error">{t(`integrations.deliveryError.${error}`)}</span>
      ) : (
        <span key="error" lang="en" className="font-mono text-xs">
          {error}
        </span>
      ),
    );
  }
  if (parts.length === 0) {
    return <span className="text-muted-foreground">{t("integrations.log.noAnswer")}</span>;
  }
  return <>{parts.flatMap((part, index) => (index === 0 ? [part] : [" · ", part]))}</>;
}
