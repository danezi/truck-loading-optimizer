import { useMutation, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Plus, RotateCw, Ban } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { answered } from "../../api/problem";
import { usePreferences, useServices } from "../../app/context";
import { useDiscardGuard } from "../../components/form";
import { LoadedContent, MoreNote, rowListClass } from "../../components/page";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Dialog, DialogClose } from "../../components/ui/dialog";
import { EmptyState } from "../../components/ui/empty-state";
import { Field } from "../../components/ui/field";
import { Input } from "../../components/ui/input";
import { RadioGroup } from "../../components/ui/radio-group";
import { Select } from "../../components/ui/select";
import { Switch } from "../../components/ui/switch";
import { formatDate, formatRelative } from "../../lib/dates";
import { useForm } from "../../lib/useForm";
import { useNow } from "../../lib/useNow";
import { z } from "../../lib/zod";
import { ActionProblem } from "./ActionProblem";
import { CheckGroup, LABEL_MAX, SYSTEM_LABEL } from "./CheckGroup";
import {
  KEYS_KEY,
  KEYS_SHOWN,
  SCOPES,
  scopeKey,
  useApiKeys,
  type Scope,
  type StoredKey,
} from "./queries";
import { SecretDialog, type ShownSecret } from "./SecretDialog";
import { isUsable, KEY_TONES, keyState, replacedKeys, type KeyState } from "./status";

/** Lifetimes offered for a new key, in days; the API allows 1 to 365 and proposes 90. */
const LIFETIMES = ["30", "90", "180", "365"] as const;
type Lifetime = (typeof LIFETIMES)[number];

/** How long a rotated key keeps working, in hours; the API allows 0 to 168. */
const OVERLAPS = ["0", "24", "168"] as const;
type Overlap = (typeof OVERLAPS)[number];

/**
 * The company's API keys: create, rotate and revoke them (IN-01, ADR-0051).
 *
 * @returns The panel.
 */
export function ApiKeys() {
  const { t } = useTranslation();
  const loaded = useApiKeys();
  const [creating, setCreating] = useState(false);
  const [secret, setSecret] = useState<ShownSecret | null>(null);
  const [all, setAll] = useState(false);
  const now = useNow();
  const addButton = useRef<HTMLButtonElement>(null);
  const add = (
    <Button
      ref={addButton}
      onClick={() => {
        setCreating(true);
      }}
    >
      <Plus aria-hidden="true" />
      {t("integrations.keys.add")}
    </Button>
  );
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-prose text-sm text-muted-foreground">{t("integrations.keys.intro")}</p>
        {loaded.data !== undefined && loaded.data.length > 0 && add}
      </div>
      <LoadedContent loaded={loaded}>
        {(keys) => {
          if (keys.length === 0) {
            return (
              <EmptyState
                icon={KeyRound}
                title={t("integrations.keys.emptyTitle")}
                body={t("integrations.keys.emptyBody")}
                action={add}
              />
            );
          }
          const replaced = replacedKeys(keys);
          const stateOf = (key: StoredKey) => keyState(key, now, replaced.has(key.id));
          const usable = keys.filter((key) => isUsable(stateOf(key)));
          const shown = all ? keys : usable;
          const ended = keys.length - usable.length;
          return (
            <>
              {ended > 0 && (
                <div className="flex">
                  <Switch
                    label={t("integrations.keys.showAll", { count: ended })}
                    checked={all}
                    onCheckedChange={setAll}
                  />
                </div>
              )}
              {shown.length === 0 ? (
                <p className="text-sm text-muted-foreground">{t("integrations.keys.noneActive")}</p>
              ) : (
                <ul className={rowListClass} aria-label={t("integrations.keys.list")}>
                  {shown.map((key) => (
                    <li key={key.id}>
                      <KeyRow
                        stored={key}
                        state={stateOf(key)}
                        now={now}
                        onSecret={setSecret}
                        returnFocus={() => addButton.current}
                      />
                    </li>
                  ))}
                </ul>
              )}
              <MoreNote shown={keys.length} limit={KEYS_SHOWN} />
            </>
          );
        }}
      </LoadedContent>
      {creating && (
        <NewKeyDialog
          onClose={() => {
            setCreating(false);
          }}
          onCreated={(created) => {
            setCreating(false);
            setSecret({
              title: t("integrations.keys.createdTitle", { name: created.name }),
              description: t("integrations.keys.createdBody"),
              label: t("integrations.keys.token"),
              value: created.token,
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

interface KeyRowProps {
  stored: StoredKey;
  state: KeyState;
  now: number;
  onSecret: (secret: ShownSecret) => void;
  returnFocus: () => HTMLElement | null;
}

function KeyRow({ stored, state, now, onSecret, returnFocus }: KeyRowProps) {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const about = [
    t("integrations.keys.created", { date: formatDate(stored.created_at, language) }),
    state === "revoked" && stored.revoked_at !== null
      ? t("integrations.keys.revokedOn", { date: formatDate(stored.revoked_at, language) })
      : t(state === "expired" ? "integrations.keys.expiredOn" : "integrations.keys.expires", {
          date: formatDate(stored.expires_at, language),
        }),
    stored.last_used_at === null
      ? t("integrations.keys.neverUsed")
      : t("integrations.keys.lastUsed", { date: formatDate(stored.last_used_at, language) }),
  ];
  // How long is left is what matters about a key that ends soon or was replaced.
  // Only for the states that show it: an unreadable expiry counts as expired and has none.
  const when =
    state === "endingSoon" || state === "replaced"
      ? formatRelative(stored.expires_at, now, language)
      : "";
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-3 px-4 py-3 text-sm">
      <div className="min-w-0 flex-1 basis-64 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-base font-medium break-words">{stored.name}</span>
          <Badge tone={KEY_TONES[state]}>{t(`integrations.keyState.${state}`, { when })}</Badge>
          {stored.rotated_from !== null && <Badge>{t("integrations.keys.replacement")}</Badge>}
        </div>
        <p className="text-muted-foreground">
          {stored.scopes.map((scope) => t(`integrations.scope.${scopeKey(scope)}`)).join(" · ")}
        </p>
        <p className="text-muted-foreground tabular-nums">{about.join(" · ")}</p>
      </div>
      {isUsable(state) && (
        <div className="flex flex-wrap gap-2">
          {/* The API rotates a key once: a replaced one is only revoked, its successor rotated. */}
          {state !== "replaced" && (
            <RotateKey stored={stored} onSecret={onSecret} returnFocus={returnFocus} />
          )}
          <RevokeKey stored={stored} returnFocus={returnFocus} />
        </div>
      )}
    </div>
  );
}

interface NewKeyValues {
  name: string;
  scopes: Scope[];
  lifetime: Lifetime;
}

const NEW_KEY = z.object({
  name: z
    .string()
    .trim()
    .min(1, "required")
    .max(LABEL_MAX, "tooLong")
    .regex(SYSTEM_LABEL, "systemLabel"),
  scopes: z.array(z.enum(SCOPES)).min(1, "chooseOne"),
  lifetime: z.enum(LIFETIMES),
});

interface NewKeyDialogProps {
  onClose: () => void;
  onCreated: (created: { name: string; token: string }) => void;
}

function NewKeyDialog({ onClose, onCreated }: NewKeyDialogProps) {
  const { t } = useTranslation();
  const { api } = useServices();
  const queryClient = useQueryClient();
  const form = useForm<NewKeyValues, z.infer<typeof NEW_KEY>>({
    initial: { name: "", scopes: [], lifetime: "90" },
    schema: NEW_KEY,
    fieldOf: (path) => (["name", "scopes"].includes(path) ? path : null),
    send: async ({ name, scopes, lifetime }) => {
      const body = { name, scopes, expires_in_days: Number(lifetime) };
      const created = answered(await api.POST("/v1/api-keys", { body }));
      // Shown first: nothing that follows may lose the only copy of the secret.
      onCreated(created);
      await queryClient.invalidateQueries({ queryKey: KEYS_KEY });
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
      title={t("integrations.keys.newTitle")}
      description={t("integrations.keys.newBody")}
      closeLabel={t("form.close")}
      actions={
        <>
          <DialogClose asChild>
            <Button variant="secondary">{t("form.cancel")}</Button>
          </DialogClose>
          <Button type="submit" form="new-key-form" loading={form.sending}>
            {t("integrations.keys.create")}
          </Button>
        </>
      }
    >
      <form
        id="new-key-form"
        onSubmit={form.submit}
        noValidate
        inert={form.sending}
        className="space-y-6"
      >
        <Field
          label={t("integrations.keys.name")}
          hint={t("integrations.labelHint")}
          error={error("name")}
        >
          {(control) => (
            <Input
              {...control}
              name="name"
              autoComplete="off"
              maxLength={LABEL_MAX}
              value={values.name}
              onChange={(event) => {
                set({ name: event.target.value });
              }}
            />
          )}
        </Field>
        <CheckGroup
          legend={t("integrations.keys.scopes")}
          hint={t("integrations.keys.scopesHint")}
          options={SCOPES.map((value) => ({
            value,
            label: t(`integrations.scope.${scopeKey(value)}`),
          }))}
          value={values.scopes}
          onChange={(scopes) => {
            set({ scopes });
          }}
          error={error("scopes")}
        />
        <Field label={t("integrations.keys.lifetime")} hint={t("integrations.keys.lifetimeHint")}>
          {(control) => (
            <Select
              {...control}
              className="max-w-xs"
              name="lifetime"
              value={values.lifetime}
              onChange={(event) => {
                const lifetime = LIFETIMES.find((value) => value === event.target.value);
                if (lifetime !== undefined) {
                  set({ lifetime });
                }
              }}
            >
              {LIFETIMES.map((days) => (
                <option key={days} value={days}>
                  {t("integrations.keys.days", { count: Number(days) })}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </form>
      <ActionProblem error={form.problem?.error ?? null} creates />
      {question}
    </Dialog>
  );
}

interface KeyActionProps {
  stored: StoredKey;
  returnFocus: () => HTMLElement | null;
}

function RotateKey({
  stored,
  onSecret,
  returnFocus,
}: KeyActionProps & {
  onSecret: (secret: ShownSecret) => void;
}) {
  const { t } = useTranslation();
  const { api } = useServices();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [overlap, setOverlap] = useState<Overlap>("24");
  // No trigger: with overlap 0 the row goes, and the focus must not go with it.
  const rotate = useMutation({
    mutationFn: async () => {
      const params = { path: { key_id: stored.id } };
      const body = { overlap_hours: Number(overlap) };
      const created = answered(await api.POST("/v1/api-keys/{key_id}/rotate", { params, body }));
      // Handed to the dialog, not returned: a mutation's result stays in its cache.
      setOpen(false);
      onSecret({
        title: t("integrations.keys.rotatedTitle", { name: created.name }),
        description: t(
          overlap === "0" ? "integrations.keys.rotatedBodyNow" : "integrations.keys.rotatedBody",
        ),
        label: t("integrations.keys.token"),
        value: created.token,
      });
      await queryClient.invalidateQueries({ queryKey: KEYS_KEY });
    },
  });
  return (
    <>
      <Button
        variant="secondary"
        onClick={() => {
          setOpen(true);
        }}
      >
        <RotateCw aria-hidden="true" />
        {t("integrations.keys.rotate")}
      </Button>
      <Dialog
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          if (!next) {
            rotate.reset();
          }
        }}
        returnFocus={returnFocus}
        title={t("integrations.keys.rotateTitle", { name: stored.name })}
        description={t("integrations.keys.rotateBody")}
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
              {t("integrations.keys.rotate")}
            </Button>
          </>
        }
      >
        <RadioGroup
          label={t("integrations.keys.overlap")}
          options={OVERLAPS.map((value) => ({ value, label: t(`integrations.overlap.h${value}`) }))}
          value={overlap}
          onValueChange={setOverlap}
        />
        <ActionProblem error={rotate.error} creates />
      </Dialog>
    </>
  );
}

function RevokeKey({ stored, returnFocus }: KeyActionProps) {
  const { t } = useTranslation();
  const { api } = useServices();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  // No trigger: the row goes once the key is revoked, and the focus must not go with it.
  const revoke = useMutation({
    mutationFn: async () => {
      const params = { path: { key_id: stored.id } };
      answered(await api.POST("/v1/api-keys/{key_id}/revoke", { params }));
      await queryClient.invalidateQueries({ queryKey: KEYS_KEY });
    },
    onSuccess: () => {
      setOpen(false);
    },
  });
  return (
    <>
      <Button
        variant="secondary"
        onClick={() => {
          setOpen(true);
        }}
      >
        <Ban aria-hidden="true" />
        {t("integrations.keys.revoke")}
      </Button>
      <Dialog
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          if (!next) {
            revoke.reset();
          }
        }}
        returnFocus={returnFocus}
        title={t("integrations.keys.revokeTitle", { name: stored.name })}
        description={t("integrations.keys.revokeBody")}
        closeLabel={t("form.close")}
        actions={
          <>
            <DialogClose asChild>
              <Button variant="secondary">{t("form.cancel")}</Button>
            </DialogClose>
            <Button
              variant="danger"
              loading={revoke.isPending}
              onClick={() => {
                revoke.mutate();
              }}
            >
              {t("integrations.keys.revoke")}
            </Button>
          </>
        }
      >
        {revoke.error !== null && <ActionProblem error={revoke.error} />}
      </Dialog>
    </>
  );
}
