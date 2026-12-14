import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";

import { cn } from "../../lib/utils";

/** Styles of {@link Button} by variant and size (shadcn/ui pattern, design tokens only). */
export const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 rounded-md text-sm font-medium whitespace-nowrap " +
    "transition-colors duration-[var(--duration-fast)] ease-standard " +
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring " +
    "disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        primary: "bg-primary text-primary-foreground shadow-sm hover:bg-primary-hover",
        secondary: "border border-input bg-surface text-surface-foreground hover:bg-muted",
        ghost: "text-foreground hover:bg-muted",
        danger: "bg-danger text-danger-foreground shadow-sm hover:bg-danger/90",
      },
      size: {
        // 44 px at least everywhere: the app runs on loading-bay tablets (ER-01).
        md: "h-11 px-4",
        lg: "h-14 px-6 text-base",
      },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

/** Props of {@link Button}: a native button, or its single child when `asChild` is set. */
export type ButtonProps = ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    /** Render the child element (e.g. a link) with the button's styles. */
    asChild?: boolean;
  };

/**
 * The action button of the design system.
 *
 * @param props - Button props, `variant`, `size` and `asChild`.
 * @returns The styled button.
 */
export function Button({ className, variant, size, asChild = false, type, ...props }: ButtonProps) {
  const classes = cn(buttonVariants({ variant, size }), className);
  if (asChild) {
    return <Slot className={classes} {...props} />;
  }
  // A plain button, not a form submit, unless the caller asks for one.
  return <button type={type ?? "button"} className={classes} {...props} />;
}
