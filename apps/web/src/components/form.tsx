/** Parts every form shares: groups of fields, number fields, and why it could not be sent. */
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useBlocker, useLocation } from "react-router";

import { ApiProblem, problemKind } from "../api/problem";
import { usePreferences, useServices } from "../app/context";
import type { Measure, NumberValue } from "../lib/fields";
import type { SendProblem } from "../lib/useForm";
import { cn } from "../lib/utils";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Dialog, DialogClose } from "./ui/dialog";
import { Field } from "./ui/field";
import { Input } from "./ui/input";
import { Select } from "./ui/select";

/** Props of {@link FormSection}. */
export interface FormSectionProps {
  /** Name of the group. */
  title: string;
  /** What to know before filling it in. */
  hint?: string;
  /** Without a card of its own, e.g. in a dialog. */
  flat?: boolean;
  /** The fields. */
  children: ReactNode;
}

/**
 * A named group of fields on a card.
 *
 * @param props - Name, hint and fields.
 * @returns The group.
 */
export function FormSection({ title, hint, flat = false, children }: FormSectionProps) {
  const id = useId();
  const body = (
    <>
      <div className="space-y-1">
        <h2 id={id} className="text-lg font-semibold">
          {title}
        </h2>
        {hint !== undefined && <p className="max-w-prose text-sm text-muted-foreground">{hint}</p>}
      </div>
      {children}
    </>
  );
  return flat ? (
    <div role="group" aria-labelledby={id} className="space-y-4">
      {body}
    </div>
  ) : (
    <Card role="group" aria-labelledby={id} className="space-y-4 p-4 shadow-panel sm:p-6">
      {body}
    </Card>
  );
}

/**
 * Fields side by side as far as they fit.
 *
 * @param props - The fields, and whether they are `wide` enough for names.
 * @returns The grid.
 */
export function FieldRow({ wide = false, children }: { wide?: boolean; children: ReactNode }) {
  return (
    <div
      className={cn(
        "grid gap-4",
        wide
          ? "grid-cols-[repeat(auto-fill,minmax(min(100%,17rem),1fr))]"
          : "grid-cols-[repeat(auto-fill,minmax(min(100%,11rem),1fr))]",
      )}
    >
      {children}
    </div>
  );
}

/** Props shared by the field components. */
interface FieldProps {
  /** Name of the control, to find it in the page. */
  name?: string;
  /** Visible label. */
  label: string;
  /** Help text. */
  hint?: string | undefined;
  /** The hint asks for care. */
  caution?: boolean;
  /** Error text. */
  error?: string | undefined;
  /** Whether it may stay empty; the label says so. */
  optional?: boolean;
}

/** Props of {@link TextField}. */
export interface TextFieldProps extends FieldProps {
  /** The text. */
  value: string;
  /** Called with the new text. */
  onChange: (value: string) => void;
}

/**
 * A one-line text with its label.
 *
 * @param props - Label, value and change handler.
 * @returns The field.
 */
export function TextField({ name, value, onChange, optional = false, ...field }: TextFieldProps) {
  const { t } = useTranslation();
  return (
    <Field {...field} {...(optional ? { optional: t("form.optional") } : {})}>
      {(control) => (
        <Input
          {...control}
          name={name}
          value={value}
          autoComplete="off"
          onChange={(event) => {
            onChange(event.target.value);
          }}
        />
      )}
    </Field>
  );
}

/** Props of {@link NumberField}. */
export interface NumberFieldProps extends FieldProps {
  /** What the number measures; decides the unit. */
  measure: Measure;
  /** Whether it may be negative. */
  signed?: boolean;
  /** The number being typed. */
  value: NumberValue;
  /** Called with the new content. */
  onChange: (value: NumberValue) => void;
}

/**
 * A number with its unit, in the units of the settings (ER-03).
 *
 * @param props - Label, measure, value and change handler.
 * @returns The field.
 */
export function NumberField(props: NumberFieldProps) {
  const { measure, signed = false, name, value, onChange, optional = false, ...field } = props;
  const { t } = useTranslation();
  const system = usePreferences((p) => p.units);
  return (
    <Field {...field} {...(optional ? { optional: t("form.optional") } : {})}>
      {(control) => (
        <Input
          {...control}
          name={name}
          value={value.text}
          autoComplete="off"
          // A number pad; type=number would drop what it cannot read. A phone's pad has no minus
          // sign, so a field that needs one gets the full keyboard.
          inputMode={signed ? "text" : measure === "plain" ? "numeric" : "decimal"}
          {...(measure === "plain" ? {} : { unit: t(`form.unit.${system}.${measure}`) })}
          onChange={(event) => {
            onChange({ ...value, text: event.target.value });
          }}
        />
      )}
    </Field>
  );
}

/** Props of {@link ChoiceField}. */
export interface ChoiceFieldProps<T extends string> extends FieldProps {
  /** The choices with their texts. */
  options: readonly { value: T; label: string }[];
  /** The chosen value. */
  value: T;
  /** Called with the new value. */
  onChange: (value: T) => void;
  /** Shown but not changeable. */
  disabled?: boolean;
}

/**
 * A choice from a list with its label.
 *
 * @param props - Label, choices, value and change handler.
 * @returns The field.
 */
export function ChoiceField<T extends string>(props: ChoiceFieldProps<T>) {
  const { options, name, value, onChange, optional = false, disabled = false, ...field } = props;
  const { t } = useTranslation();
  return (
    <Field {...field} {...(optional ? { optional: t("form.optional") } : {})}>
      {(control) => (
        <Select
          {...control}
          name={name}
          value={value}
          disabled={disabled}
          onChange={(event) => {
            const option = options.find((o) => o.value === event.target.value);
            if (option) {
              onChange(option.value);
            }
          }}
        >
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}

/** Props of {@link SendProblemNote}. */
export interface SendProblemNoteProps {
  /** The problem as given by the form, or `null`. */
  problem: SendProblem | null;
  /** The texts: of a form that is saved, or of a file that is imported. */
  texts?:
    | "form.problem"
    | "import.problem"
    | "newPlan.problem"
    | "plan.recomputeProblem"
    | "split.problem"
    | "variants.problem";
}

/**
 * Why a form could not be sent and what to do. Nothing is lost: the entries stay in the form.
 *
 * @param props - The problem and which texts describe it.
 * @returns The message, or nothing.
 */
export function SendProblemNote({ problem, texts = "form.problem" }: SendProblemNoteProps) {
  const { t } = useTranslation();
  if (problem === null) {
    return null;
  }
  const { error, rest } = problem;
  const status = error instanceof ApiProblem ? error.status : null;
  const kind =
    status === 401
      ? "signedOut"
      : status === 403
        ? "forbidden"
        : status === 404
          ? "gone"
          : status !== null && status < 500
            ? "refused"
            : problemKind(error) === "offline"
              ? "offline"
              : "failed";
  return (
    <Alert tone="danger" title={t(`${texts}.${kind}`)}>
      {rest.length > 0 && (
        <ul className="list-disc space-y-1 pl-4">
          {rest.map((detail) => (
            <li key={`${detail.path} ${detail.message}`} lang="en" className="break-words">
              {detail.message}
            </li>
          ))}
        </ul>
      )}
    </Alert>
  );
}

/** Guard of unsaved entries. */
export interface UnsavedGuard {
  /** The question, shown when the user is about to leave. */
  dialog: ReactNode;
  /** Let the next page change pass: the entries are saved. */
  release: () => void;
}

/**
 * Ask before the unsaved entries of this page are lost. The session remembers that there are some:
 * when it ends, the hidden page is guarded from the sign-in form (ADR-0038).
 *
 * @param dirty - Whether there are unsaved entries.
 * @returns The dialog to render and a way to let a page change pass.
 */
export function useUnsavedGuard(dirty: boolean): UnsavedGuard {
  const { session } = useServices();
  const { key } = useLocation();
  const { dialog, release } = useLeaveGuard(dirty);
  useEffect(() => {
    const { unsavedAt, setUnsaved } = session.getState();
    if (dirty) {
      setUnsaved(key);
    } else if (unsavedAt === key) {
      setUnsaved(null);
    }
  }, [session, dirty, key]);
  return {
    dialog,
    release: () => {
      release();
      session.getState().setUnsaved(null);
    },
  };
}

/**
 * Ask before leaving: on a link, the back button, a reload or a closed tab.
 *
 * @param dirty - Whether there is something to lose.
 * @returns The dialog to render and a way to let a page change pass.
 */
export function useLeaveGuard(dirty: boolean): UnsavedGuard {
  const { t } = useTranslation();
  const released = useRef(false);
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty &&
      !released.current &&
      // The address of a form can differ from the page before in its query only.
      currentLocation.pathname + currentLocation.search !==
        nextLocation.pathname + nextLocation.search,
  );
  useEffect(() => {
    if (!dirty) {
      return;
    }
    const ask = (event: BeforeUnloadEvent) => {
      if (!released.current) {
        event.preventDefault();
      }
    };
    window.addEventListener("beforeunload", ask);
    return () => {
      window.removeEventListener("beforeunload", ask);
    };
  }, [dirty]);
  return {
    release: () => {
      released.current = true;
    },
    dialog: (
      <Dialog
        open={blocker.state === "blocked"}
        onOpenChange={(open) => {
          if (!open) {
            blocker.reset?.();
          }
        }}
        title={t("form.leaveTitle")}
        description={t("form.leaveBody")}
        closeLabel={t("form.close")}
        actions={
          <>
            <DialogClose asChild>
              <Button variant="secondary">{t("form.stay")}</Button>
            </DialogClose>
            <Button
              variant="danger"
              onClick={() => {
                blocker.proceed?.();
              }}
            >
              {t("form.leave")}
            </Button>
          </>
        }
      />
    ),
  };
}

/** Guard of the entries in a dialog. */
export interface DiscardGuard {
  /** Closes the dialog, after a question when something was entered. */
  close: () => void;
  /** The question; render it inside the dialog. */
  question: ReactNode;
}

/**
 * Ask before the entries of a dialog are lost: on Escape, a click beside it, the cross or Cancel.
 *
 * @param dirty - Whether something was entered.
 * @param onClose - Closes the dialog.
 * @returns The way to close and the question to render.
 */
export function useDiscardGuard(dirty: boolean, onClose: () => void): DiscardGuard {
  const { t } = useTranslation();
  const [asking, setAsking] = useState(false);
  return {
    close: () => {
      if (dirty) {
        setAsking(true);
      } else {
        onClose();
      }
    },
    question: (
      <Dialog
        open={asking}
        onOpenChange={setAsking}
        title={t("form.discardTitle")}
        description={t("form.discardBody")}
        closeLabel={t("form.close")}
        actions={
          <>
            <DialogClose asChild>
              <Button variant="secondary">{t("form.keepEditing")}</Button>
            </DialogClose>
            <Button variant="danger" onClick={onClose}>
              {t("form.discard")}
            </Button>
          </>
        }
      />
    ),
  };
}
