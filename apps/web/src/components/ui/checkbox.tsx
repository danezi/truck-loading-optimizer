import { Check, Minus } from "lucide-react";
import { Checkbox as Primitive } from "radix-ui";
import { useId, type ComponentProps } from "react";

import { cn } from "../../lib/utils";
import { choiceRowClass } from "./choice-row";
import { FieldNotes, noteIds } from "./field-notes";

/** Props of {@link Checkbox}. */
export type CheckboxProps = Omit<ComponentProps<typeof Primitive.Root>, "children" | "id"> & {
  /** Visible label; the whole 44 px row toggles the box. */
  label: string;
  /** What the choice means. */
  hint?: string | undefined;
  /** The hint asks for care, e.g. at a value nobody has verified. */
  caution?: boolean | undefined;
  /** What is wrong, e.g. a confirmation that is missing. */
  error?: string | undefined;
};

/**
 * A yes/no choice that takes effect with the form, e.g. "Nothing on top". `"indeterminate"`
 * shows a dash: some of several things are chosen.
 *
 * @param props - Label and Radix checkbox props.
 * @returns The labelled checkbox.
 */
export function Checkbox({ label, hint, caution, error, className, ...props }: CheckboxProps) {
  const id = useId();
  const box = (
    <label htmlFor={id} className={choiceRowClass}>
      <Primitive.Root
        id={id}
        aria-describedby={noteIds({ id, hint, error })}
        aria-invalid={error ? true : undefined}
        className={cn(
          "group focus-ring grid size-5 shrink-0 place-items-center rounded-sm border border-input " +
            "bg-surface aria-invalid:border-danger disabled:cursor-not-allowed disabled:opacity-50 " +
            "data-[state=checked]:border-primary data-[state=checked]:bg-primary " +
            "data-[state=indeterminate]:border-primary data-[state=indeterminate]:bg-primary",
          className,
        )}
        {...props}
      >
        <Primitive.Indicator className="text-primary-foreground">
          <Check
            aria-hidden="true"
            className="size-4 group-data-[state=indeterminate]:hidden"
            strokeWidth={3}
          />
          <Minus
            aria-hidden="true"
            className="hidden size-4 group-data-[state=indeterminate]:block"
            strokeWidth={3}
          />
        </Primitive.Indicator>
      </Primitive.Root>
      {label}
    </label>
  );
  return hint || error ? (
    <div className="space-y-1">
      {box}
      <FieldNotes id={id} hint={hint} caution={caution} error={error} />
    </div>
  ) : (
    box
  );
}
