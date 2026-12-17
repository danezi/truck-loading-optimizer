import { RadioGroup as Primitive } from "radix-ui";
import { useId } from "react";

import { choiceRowClass } from "./choice-row";
import { FieldNotes, noteIds } from "./field-notes";

/** One choice of a {@link RadioGroup}. */
export interface RadioOption<T extends string> {
  /** Value given to `onValueChange`. */
  value: T;
  /** Visible label. */
  label: string;
  /** Whether the choice cannot be picked. */
  disabled?: boolean;
}

/** Props of {@link RadioGroup}. */
export interface RadioGroupProps<T extends string> {
  /** Visible name of the group. */
  label: string;
  /** The choices, two to about six; use a `Select` for more. */
  options: readonly RadioOption<T>[];
  /** The chosen value. */
  value: T;
  /** Called with the new value. */
  onValueChange: (value: T) => void;
  /** What the choice means. */
  hint?: string | undefined;
  /** What is wrong. */
  error?: string | undefined;
}

/**
 * One choice out of a few, all visible. Arrow keys move the choice.
 *
 * @param props - Name, choices, value and change handler.
 * @returns The labelled group.
 */
export function RadioGroup<T extends string>(props: RadioGroupProps<T>) {
  const { label, options, value, onValueChange, hint, error } = props;
  const id = useId();
  return (
    <div className="space-y-1">
      <p id={id} className="text-sm font-medium">
        {label}
      </p>
      <Primitive.Root
        aria-labelledby={id}
        aria-describedby={noteIds({ id, hint, error })}
        aria-invalid={error ? true : undefined}
        value={value}
        onValueChange={(next) => {
          const option = options.find((o) => o.value === next);
          if (option) {
            onValueChange(option.value);
          }
        }}
      >
        {options.map((option) => (
          <label key={option.value} htmlFor={`${id}-${option.value}`} className={choiceRowClass}>
            <Primitive.Item
              id={`${id}-${option.value}`}
              value={option.value}
              disabled={option.disabled ?? false}
              className={
                "focus-ring grid size-5 shrink-0 place-items-center rounded-full border border-input " +
                "bg-surface disabled:cursor-not-allowed disabled:opacity-50 " +
                "data-[state=checked]:border-primary"
              }
            >
              <Primitive.Indicator className="size-2.5 rounded-full bg-primary" />
            </Primitive.Item>
            {option.label}
          </label>
        ))}
      </Primitive.Root>
      <FieldNotes id={id} hint={hint} error={error} />
    </div>
  );
}
