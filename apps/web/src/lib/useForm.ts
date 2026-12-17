/** State of a form: values, errors per field, and sending it. */
import { useEffect, useRef, useState, type SyntheticEvent } from "react";
import { useTranslation } from "react-i18next";
import type { z } from "./zod";

import { ApiProblem, type FieldError } from "../api/problem";
import type { FieldErrorCode } from "./fields";

/** What went wrong when a form was sent. */
export interface SendProblem {
  /** What sending threw. */
  error: unknown;
  /** What the server found wrong and no field of the form shows. */
  rest: readonly FieldError[];
}

/** Options of {@link useForm}. */
export interface FormOptions<V extends object, O> {
  /** Values to start with. */
  initial: V;
  /**
   * Checks the values and turns them into what `send` takes. Its messages are error codes. A
   * function when the rules depend on the values.
   */
  schema: z.ZodType<O> | ((values: V) => z.ZodType<O>);
  /** Sends the checked values; the form's own values come along. */
  send: (output: O, values: V) => Promise<void> | void;
  /** The field of a path in the server's answer, or `null`; the paths are the same by default. */
  fieldOf?: (path: string) => string | null;
}

/** A form. */
export interface Form<V extends object> {
  /** Current values. */
  values: V;
  /** Change some values. */
  set: (patch: Partial<V>) => void;
  /** Translated error of a field, by its path in the values, e.g. `supports.0.x`. */
  error: (path: string) => string | undefined;
  /** Check and send; for the form's `onSubmit`. */
  submit: (event: SyntheticEvent) => void;
  /** Whether the form is being sent; make its fields `inert` so that no entry misses the request. */
  sending: boolean;
  /** Why it could not be sent, or `null`. */
  problem: SendProblem | null;
  /** Whether a value was changed. */
  dirty: boolean;
}

interface ServerErrors<V> {
  values: V;
  messages: ReadonlyMap<string, string>;
}

/**
 * Keep a form. Errors appear when it is first sent and then follow every change; what the server
 * refuses is shown at its field until that field is changed.
 *
 * @param options - Start values, schema and what to do with the result.
 * @returns The form.
 */
export function useForm<V extends object, O>(options: FormOptions<V, O>): Form<V> {
  const { initial, schema, send, fieldOf = (path: string) => path } = options;
  const { t } = useTranslation();
  const [values, setValues] = useState(initial);
  const [attempts, setAttempts] = useState(0);
  const [refused, setRefused] = useState<ServerErrors<V> | null>(null);
  const [problem, setProblem] = useState<SendProblem | null>(null);
  const [sending, setSending] = useState(false);
  const [dirty, setDirty] = useState(false);
  const sent = useRef<HTMLElement>(null);
  const focused = useRef<Element>(null);

  const check = (current: V): z.ZodSafeParseResult<O> => {
    const rules: z.ZodType<O> = typeof schema === "function" ? schema(current) : schema;
    return rules.safeParse(current);
  };

  const messages = (() => {
    const found = new Map<string, string>();
    if (attempts === 0) {
      return found;
    }
    for (const [path, message] of refused?.messages ?? []) {
      const field = path.split(".")[0] as keyof V;
      if (refused?.values[field] === values[field]) {
        found.set(path, message);
      }
    }
    for (const issue of check(values).error?.issues ?? []) {
      const path = issue.path.join(".");
      if (!found.has(path)) {
        found.set(path, t(`form.error.${issue.message as FieldErrorCode}`));
      }
    }
    return found;
  })();

  useEffect(() => {
    // The fields take no input while the form is sent (`inert`): the focus they lost comes back.
    if (!sending && focused.current instanceof HTMLElement) {
      if (document.activeElement === document.body) {
        focused.current.focus();
      }
      focused.current = null;
    }
  }, [sending]);

  useEffect(() => {
    if (attempts > 0) {
      sent.current?.querySelector<HTMLElement>("[aria-invalid=true]")?.focus();
    }
  }, [attempts, refused]);

  const run = async (output: O) => {
    setSending(true);
    setProblem(null);
    setRefused(null);
    try {
      await send(output, values);
    } catch (error) {
      const details = error instanceof ApiProblem ? error.details : [];
      const placed = details.map((detail) => ({ detail, field: fieldOf(detail.path) }));
      setRefused({
        values,
        messages: new Map(
          placed.flatMap(({ detail, field }) => (field === null ? [] : [[field, detail.message]])),
        ),
      });
      setProblem({
        error,
        rest: placed.flatMap(({ detail, field }) => (field === null ? [detail] : [])),
      });
    } finally {
      setSending(false);
    }
  };

  return {
    values,
    set: (patch) => {
      setDirty(true);
      setValues((before) => ({ ...before, ...patch }));
    },
    error: (path) => messages.get(path),
    submit: (event) => {
      event.preventDefault();
      // A form in a dialog must not send the form the dialog was opened from (React bubbles
      // through portals).
      event.stopPropagation();
      if (sending) {
        return;
      }
      // After a refused attempt the focus goes to the first wrong field of this element.
      sent.current = event.currentTarget as HTMLElement;
      focused.current = document.activeElement;
      setAttempts((n) => n + 1);
      const result = check(values);
      if (result.success) {
        void run(result.data);
      }
    },
    sending,
    problem,
    dirty,
  };
}
