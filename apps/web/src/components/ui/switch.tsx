import { Switch as Primitive } from "radix-ui";
import { useId, type ComponentProps } from "react";

import { cn } from "../../lib/utils";
import { choiceRowClass } from "./choice-row";

/** Props of {@link Switch}. */
export type SwitchProps = Omit<ComponentProps<typeof Primitive.Root>, "children" | "id"> & {
  /** Visible label; the whole 44 px row toggles the switch. */
  label: string;
  /** What the setting means, shown under it and read with it by screen readers. */
  description?: string;
};

/**
 * An on/off setting that takes effect at once, e.g. "Show labels".
 *
 * @param props - Label and Radix switch props.
 * @returns The labelled switch.
 */
export function Switch({ label, description, className, ...props }: SwitchProps) {
  const id = useId();
  const switchRow = (
    <label htmlFor={id} className={cn(choiceRowClass, "justify-between gap-4")}>
      {label}
      <Primitive.Root
        id={id}
        {...(description === undefined ? {} : { "aria-describedby": `${id}-description` })}
        className={cn(
          "focus-ring inline-flex h-6 w-11 shrink-0 items-center rounded-full border border-input " +
            "bg-muted px-0.75 transition-colors duration-[var(--duration-fast)] ease-standard " +
            "disabled:cursor-not-allowed disabled:opacity-50 " +
            "data-[state=checked]:border-primary data-[state=checked]:bg-primary",
          className,
        )}
        {...props}
      >
        <Primitive.Thumb
          className={
            "block size-4 rounded-full bg-muted-foreground transition-transform " +
            "duration-[var(--duration-fast)] ease-standard data-[state=checked]:translate-x-5 " +
            "data-[state=checked]:bg-primary-foreground"
          }
        />
      </Primitive.Root>
    </label>
  );
  if (description === undefined) {
    return switchRow;
  }
  return (
    <div>
      {switchRow}
      <p id={`${id}-description`} className="text-xs text-muted-foreground">
        {description}
      </p>
    </div>
  );
}
