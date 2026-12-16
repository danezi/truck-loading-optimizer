import { CircleAlert } from "lucide-react";
import { Label } from "radix-ui";
import { useId, type ReactNode } from "react";

/** Attributes {@link Field} gives to its control, so label, hint and error belong to it. */
export interface FieldControlProps {
  /** Id the label points to. */
  id: string;
  /** Ids of the hint and the error. */
  "aria-describedby": string | undefined;
  /** Set while there is an error. */
  "aria-invalid": true | undefined;
}

/** Props of {@link Field}. */
export interface FieldProps {
  /** Visible label. */
  label: string;
  /** Help text, e.g. the unit or the expected format. */
  hint?: string | undefined;
  /** Error text: what is wrong and how to fix it. */
  error?: string | undefined;
  /** Renders the control with the given attributes. */
  children: (control: FieldControlProps) => ReactNode;
}

/**
 * Label, control, hint and error of one form field, linked for screen readers (ER-04).
 *
 * @param props - Texts and the control's render function.
 * @returns The field.
 * @example
 * <Field label="Height" hint="In cm">{(control) => <Input {...control} />}</Field>
 */
export function Field({ label, hint, error, children }: FieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const describedBy = [hint && hintId, error && errorId].filter(Boolean).join(" ");
  return (
    <div className="space-y-2">
      <Label.Root htmlFor={id} className="block text-sm font-medium">
        {label}
      </Label.Root>
      {children({
        id,
        "aria-describedby": describedBy || undefined,
        "aria-invalid": error ? true : undefined,
      })}
      {hint && (
        <p id={hintId} className="text-sm text-muted-foreground">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} className="flex items-start gap-2 text-sm text-danger">
          <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {error}
        </p>
      )}
    </div>
  );
}
