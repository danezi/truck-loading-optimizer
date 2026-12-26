import { useId } from "react";

import { Checkbox } from "../../components/ui/checkbox";
import { FieldNotes, noteIds } from "../../components/ui/field-notes";

/** Props of {@link CheckGroup}. */
export interface CheckGroupProps<T extends string> {
  /** Name of the group. */
  legend: string;
  /** What to know before choosing. */
  hint?: string;
  /** The choices, with their labels. */
  options: readonly { value: T; label: string }[];
  /** What is chosen. */
  value: readonly T[];
  /** Called with the new choice, in the order of `options`. */
  onChange: (value: T[]) => void;
  /** Error text, e.g. that nothing is chosen. */
  error?: string | undefined;
}

/**
 * Several yes/no choices under one name, e.g. the scopes of a key (ER-04).
 *
 * @param props - Legend, choices and change handler.
 * @returns The group.
 */
export function CheckGroup<T extends string>(props: CheckGroupProps<T>) {
  const { legend, hint, options, value, onChange, error } = props;
  const id = useId();
  return (
    <fieldset
      aria-describedby={noteIds({ id, hint, error })}
      aria-invalid={error ? true : undefined}
      className="space-y-2"
    >
      <legend className="mb-2 text-sm font-medium">{legend}</legend>
      {/* Two columns at most: a resource's reading and writing stay side by side. */}
      <div className="grid gap-x-6 sm:grid-cols-2">
        {options.map((option) => (
          <Checkbox
            key={option.value}
            label={option.label}
            checked={value.includes(option.value)}
            onCheckedChange={(checked) => {
              const next = new Set(value);
              if (checked === true) {
                next.add(option.value);
              } else {
                next.delete(option.value);
              }
              onChange(options.map((o) => o.value).filter((v) => next.has(v)));
            }}
          />
        ))}
      </div>
      <FieldNotes id={id} hint={hint} error={error} />
    </fieldset>
  );
}

/** A system label as the API accepts it, e.g. "SAP ERP production" (no person's name). */
export const SYSTEM_LABEL = /^[A-Za-z0-9 ._-]+$/;

/** Longest system label the API accepts. */
export const LABEL_MAX = 60;
