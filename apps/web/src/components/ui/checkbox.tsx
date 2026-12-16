import { Check, Minus } from "lucide-react";
import { Checkbox as Primitive } from "radix-ui";
import { useId, type ComponentProps } from "react";

import { cn } from "../../lib/utils";
import { choiceRowClass } from "./choice-row";

/** Props of {@link Checkbox}. */
export type CheckboxProps = Omit<ComponentProps<typeof Primitive.Root>, "children" | "id"> & {
  /** Visible label; the whole 44 px row toggles the box. */
  label: string;
};

/**
 * A yes/no choice that takes effect with the form, e.g. "Nothing on top". `"indeterminate"`
 * shows a dash: some of several things are chosen.
 *
 * @param props - Label and Radix checkbox props.
 * @returns The labelled checkbox.
 */
export function Checkbox({ label, className, ...props }: CheckboxProps) {
  const id = useId();
  return (
    <label htmlFor={id} className={choiceRowClass}>
      <Primitive.Root
        id={id}
        className={cn(
          "group focus-ring grid size-5 shrink-0 place-items-center rounded-sm border border-input " +
            "bg-surface disabled:cursor-not-allowed disabled:opacity-50 " +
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
}
