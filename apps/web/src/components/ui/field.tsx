import { Label } from "radix-ui";
import { useId, type ReactNode } from "react";

import { FieldNotes, noteIds } from "./field-notes";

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
  /** Word behind the label of a field that may stay empty, e.g. "optional". */
  optional?: string;
  /** Help text, e.g. the unit or the expected format. */
  hint?: string | undefined;
  /** The hint asks for care, e.g. at a value nobody has verified. */
  caution?: boolean | undefined;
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
export function Field({ label, optional, hint, caution, error, children }: FieldProps) {
  const id = useId();
  return (
    <div className="space-y-2">
      <Label.Root htmlFor={id} className="block text-sm font-medium">
        {label}
        {optional !== undefined && (
          <span className="font-normal text-muted-foreground"> ({optional})</span>
        )}
      </Label.Root>
      {children({
        id,
        "aria-describedby": noteIds({ id, hint, error }),
        "aria-invalid": error ? true : undefined,
      })}
      <FieldNotes id={id} hint={hint} caution={caution} error={error} />
    </div>
  );
}
