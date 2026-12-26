import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Ban, ChevronRight, Plus, RotateCw, Webhook as WebhookIcon } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { answered } from "../../api/problem";
import { usePreferences, useServices } from "../../app/context";
import { MAIN_ID } from "../../app/shell-context";
import { useDiscardGuard } from "../../components/form";
import { LoadedContent, rowContentClass, rowLinkClass, rowListClass } from "../../components/page";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Dialog, DialogClose } from "../../components/ui/dialog";
import { EmptyState } from "../../components/ui/empty-state";
import { Field } from "../../components/ui/field";
import { Input } from "../../components/ui/input";
import { Switch } from "../../components/ui/switch";
import { formatDate } from "../../lib/dates";
import { useForm } from "../../lib/useForm";
import { z } from "../../lib/zod";
import { ActionProblem } from "./ActionProblem";
import { CheckGroup, LABEL_MAX, SYSTEM_LABEL } from "./CheckGroup";
import {
  EVENTS,
  useWebhooks,
  WEBHOOKS_KEY,
  webhooksOff,
  type EventType,
  type Webhook,
} from "./queries";
import { SecretDialog, type ShownSecret } from "./SecretDialog";

/** Longest address the API accepts. */
const URL_MAX = 2048;

/**
 * The company's webhooks: subscribe an address, open one to manage it (IN-01, ADR-0053).
 *
 * @returns The panel.
 */
export function Webhooks() {
  const { t } = useTranslation();
  const loaded = useWebhooks();
  const [creating, setCreating] = useState(false);
  const [secret, setSecret] = useState<ShownSecret | null>(null);
  const [all, setAll] = useState(false);
  const addButton = useRef<HTMLButtonElement>(null);
  // Without a signing key the server cannot sign anything: an operator must set it up first.
  if (webhooksOff(loaded.error)) {
    return <NotConfigured />;
  }
  const add = (
    <Button
      ref={addButton}
      onClick={() => {
        setCreating(true);
      }}
    >
      <Plus aria-hidden="true" />
      {t("integrations.hooks.add")}
    </Button>
  );
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-prose text-sm text-muted-foreground">{t("integrations.hooks.intro")}</p>
        {loaded.data !== undefined && loaded.data.length > 0 && add}
      </div>
      <LoadedContent loaded={loaded}>
        {(hooks) => {
          if (hooks.length === 0) {
            return (
              <EmptyState
                icon={WebhookIcon}
                title={t("integrations.hooks.emptyTitle")}
                body={t("integrations.hooks.emptyBody")}
                action={add}
              />
            );
          }
          const active = hooks.filter((hook) => hook.active);
          const shown = all ? hooks : active;
          const disabled = hooks.length - active.length;
          return (
            <>
              {disabled > 0 && (
                <div className="flex">
                  <Switch
                    label={t("integrations.hooks.showAll", { count: disabled })}
                    checked={all}
                    onCheckedChange={setAll}
                  />
                </div>
              )}
              {shown.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  {t("integrations.hooks.noneActive")}
                </p>
              ) : (
                <ul className={rowListClass} aria-label={t("integrations.hooks.list")}>
                  {shown.map((hook) => (
                    <li key={hook.id}>
                      <WebhookRow hook={hook} showState={all} />
                    </li>
                  ))}
                </ul>
              )}
            </>
          );
        }}
      </LoadedContent>
      {creating && (
        <NewWebhookDialog
          onClose={() => {
            setCreating(false);
          }}
          onCreated={(created) => {
            setCreating(false);
            setSecret({
              title: t("integrations.hooks.createdTitle", { name: created.label }),
              description: t("integrations.hooks.createdBody"),
              label: t("integrations.hooks.secret"),
              value: created.secret,
            });
          }}
        />
      )}
      <SecretDialog
        secret={secret}
        onClose={() => {
          setSecret(null);
        }}
        returnFocus={() => addButton.current}
      />
    </div>
  );
}

/**
 * Said instead of the webhooks when the server has no signing key (503).
 *
 * @returns The note.
 */
export function NotConfigured() {
  const { t } = useTranslation();
  return (
    <EmptyState
      icon={WebhookIcon}
      title={t("integrations.hooks.offTitle")}
      body={t("integrations.hooks.offBody")}
    />
  );
}

// The state is only worth a badge when disabled webhooks are shown too.
function WebhookRow({ hook, showState }: { hook: Webhook; showState: boolean }) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  return (
    <Link to={`/settings/integrations/webhooks/${hook.id}`} className={rowLinkClass}>
      <span className={rowContentClass}>
        <span className="min-w-0 flex-1 basis-64 space-y-1">
          <span className="flex flex-wrap items-center gap-2">
            <span className="text-base font-medium break-words">{hook.label}</span>
            {showState && (
              <Badge tone={hook.active ? "success" : "neutral"}>
                {t(hook.active ? "integrations.hooks.active" : "integrations.hooks.disabled")}
              </Badge>
            )}
          </span>
          <span className="block font-mono text-xs break-all text-muted-foreground">
            {hook.url}
          </span>
          <span className="block text-muted-foreground">
            {[
              hook.events.map((event) => t(`integrations.event.${eventKey(event)}`)).join(", "),
              t("integrations.hooks.created", { date: formatDate(hook.created_at, language) }),
            ].join(" · ")}
          </span>
        </span>
      </span>
      <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-muted-foreground" />
    </Link>
  );
}

/**
 * Key of an event's name in the translations: dots separate keys there.
 *
 * @param event - The event type.
 * @returns `planReady` or `loadingFinished`.
 */
export function eventKey(event: EventType): "planReady" | "loadingFinished" {
  return event === "plan.ready" ? "planReady" : "loadingFinished";
}

interface NewWebhookValues {
  label: string;
  url: string;
  events: EventType[];
}

const NEW_WEBHOOK = z.object({
  label: z
    .string()
    .trim()
    .min(1, "required")
    .max(LABEL_MAX, "tooLong")
    .regex(SYSTEM_LABEL, "systemLabel"),
  // Only the shape is checked here. The server decides the rest (https, or http where an operator
  // allows it for development; a public address, its port, no user name): its rules apply.
  url: z
    .string()
    .trim()
    .min(1, "required")
    .max(URL_MAX, "tooLong")
    .regex(/^https?:\/\/[^\s]+$/i, "https"),
  events: z.array(z.enum(EVENTS)).min(1, "chooseOne"),
});

interface NewWebhookDialogProps {
  onClose: () => void;
  onCreated: (created: { label: string; secret: string }) => void;
}

function NewWebhookDialog({ onClose, onCreated }: NewWebhookDialogProps) {
  const { t } = useTranslation();
  const { api } = useServices();
  const queryClient = useQueryClient();
  const form = useForm<NewWebhookValues, z.infer<typeof NEW_WEBHOOK>>({
    initial: { label: "", url: "", events: [] },
    schema: NEW_WEBHOOK,
    fieldOf: (path) => (["label", "url", "events"].includes(path) ? path : null),
    send: async (body) => {
      const created = answered(await api.POST("/v1/webhooks", { body }));
      // Shown first: nothing that follows may lose the only copy of the secret.
      onCreated(created);
      await queryClient.invalidateQueries({ queryKey: WEBHOOKS_KEY });
    },
  });
  const { values, set, error } = form;
  const { close, question } = useDiscardGuard(form.dirty, onClose);
  return (
    <Dialog
      open
      size="lg"
      onOpenChange={(open) => {
        if (!open) {
          close();
        }
      }}
      title={t("integrations.hooks.newTitle")}
      description={t("integrations.hooks.newBody")}
      closeLabel={t("form.close")}
      actions={
        <>
          <DialogClose asChild>
            <Button variant="secondary">{t("form.cancel")}</Button>
          </DialogClose>
          <Button type="submit" form="new-webhook-form" loading={form.sending}>
            {t("integrations.hooks.create")}
          </Button>
        </>
      }
    >
      <form
        id="new-webhook-form"
        onSubmit={form.submit}
        noValidate
        inert={form.sending}
        className="space-y-6"
      >
        <Field
          label={t("integrations.hooks.label")}
          hint={t("integrations.labelHint")}
          error={error("label")}
        >
          {(control) => (
            <Input
              {...control}
              name="label"
              autoComplete="off"
              maxLength={LABEL_MAX}
              value={values.label}
              onChange={(event) => {
                set({ label: event.target.value });
              }}
            />
          )}
        </Field>
        <Field
          label={t("integrations.hooks.url")}
          hint={t("integrations.hooks.urlHint")}
          error={error("url")}
        >
          {(control) => (
            <Input
              {...control}
              name="url"
              type="url"
              inputMode="url"
              autoComplete="off"
              spellCheck={false}
              maxLength={URL_MAX}
              placeholder="https://tms.example.com/tlo/events"
              value={values.url}
              onChange={(event) => {
                set({ url: event.target.value });
              }}
            />
          )}
        </Field>
        <CheckGroup
          legend={t("integrations.hooks.events")}
          options={EVENTS.map((value) => ({
            value,
            label: t(`integrations.event.${eventKey(value)}`),
          }))}
          value={values.events}
          onChange={(events) => {
            set({ events });
          }}
          error={error("events")}
        />
      </form>
      <ActionProblem error={form.problem?.error ?? null} creates />
      {question}
    </Dialog>
  );
}

/**
 * Gives a webhook a new secret after a question; the old one stops at once.
 *
 * @param props - The webhook.
 * @returns The button, its dialog and the dialog that shows the new secret.
 */
export function RotateSecret({ hook }: { hook: Webhook }) {
  const { t } = useTranslation();
  const { api } = useServices();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [secret, setSecret] = useState<ShownSecret | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const rotate = useMutation({
    mutationFn: async () => {
      const params = { path: { subscription_id: hook.id } };
      const rotated = answered(
        await api.POST("/v1/webhooks/{subscription_id}/rotate-secret", { params }),
      );
      // Handed to the dialog, not returned: a mutation's result stays in its cache.
      setOpen(false);
      setSecret({
        title: t("integrations.hooks.rotatedTitle", { name: hook.label }),
        description: t("integrations.hooks.rotatedBody"),
        label: t("integrations.hooks.secret"),
        value: rotated.secret,
      });
      await queryClient.invalidateQueries({ queryKey: WEBHOOKS_KEY });
    },
  });
  return (
    <>
      <Dialog
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          if (!next) {
            rotate.reset();
          }
        }}
        trigger={
          <Button ref={button} variant="secondary">
            <RotateCw aria-hidden="true" />
            {t("integrations.hooks.rotate")}
          </Button>
        }
        title={t("integrations.hooks.rotateTitle", { name: hook.label })}
        description={t("integrations.hooks.rotateBody")}
        closeLabel={t("form.close")}
        actions={
          <>
            <DialogClose asChild>
              <Button variant="secondary">{t("form.cancel")}</Button>
            </DialogClose>
            <Button
              loading={rotate.isPending}
              onClick={() => {
                rotate.mutate();
              }}
            >
              {t("integrations.hooks.rotate")}
            </Button>
          </>
        }
      >
        {rotate.error !== null && <ActionProblem error={rotate.error} creates />}
      </Dialog>
      <SecretDialog
        secret={secret}
        onClose={() => {
          setSecret(null);
        }}
        returnFocus={() => button.current}
      />
    </>
  );
}

/**
 * Stops a webhook for good after a question.
 *
 * @param props - The webhook.
 * @returns The button and its dialog.
 */
export function DisableWebhook({ hook }: { hook: Webhook }) {
  const { t } = useTranslation();
  const { api } = useServices();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const disable = useMutation({
    mutationFn: async () => {
      const params = { path: { subscription_id: hook.id } };
      answered(await api.POST("/v1/webhooks/{subscription_id}/disable", { params }));
      await queryClient.invalidateQueries({ queryKey: WEBHOOKS_KEY });
    },
    onSuccess: () => {
      setOpen(false);
    },
  });
  // No trigger: the buttons go once the webhook is disabled, the focus goes to the page.
  return (
    <>
      <Button
        variant="secondary"
        onClick={() => {
          setOpen(true);
        }}
      >
        <Ban aria-hidden="true" />
        {t("integrations.hooks.disable")}
      </Button>
      <Dialog
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          if (!next) {
            disable.reset();
          }
        }}
        returnFocus={() => document.getElementById(MAIN_ID)}
        title={t("integrations.hooks.disableTitle", { name: hook.label })}
        description={t("integrations.hooks.disableBody")}
        closeLabel={t("form.close")}
        actions={
          <>
            <DialogClose asChild>
              <Button variant="secondary">{t("form.cancel")}</Button>
            </DialogClose>
            <Button
              variant="danger"
              loading={disable.isPending}
              onClick={() => {
                disable.mutate();
              }}
            >
              {t("integrations.hooks.disable")}
            </Button>
          </>
        }
      >
        {disable.error !== null && <ActionProblem error={disable.error} />}
      </Dialog>
    </>
  );
}
