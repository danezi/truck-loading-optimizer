import { cva, type VariantProps } from "class-variance-authority";
import { LoaderCircle } from "lucide-react";
import { Slot } from "radix-ui";
import type { ComponentProps } from "react";

import { cn } from "../../lib/utils";

/** Styles of {@link Button} by variant and size (shadcn/ui pattern, design tokens only). */
export const buttonVariants = cva(
  "focus-ring inline-flex items-center justify-center gap-2 rounded-md text-sm font-medium whitespace-nowrap " +
    "transition-colors duration-[var(--duration-fast)] ease-standard " +
    "disabled:pointer-events-none disabled:opacity-50 aria-busy:cursor-progress " +
    "[&_svg]:shrink-0",
  {
    variants: {
      variant: {
        primary:
          "bg-primary text-primary-foreground shadow-sm hover:bg-primary-hover active:bg-primary-hover",
        secondary:
          "border border-input bg-surface text-surface-foreground hover:bg-accent hover:text-accent-foreground active:bg-accent",
        ghost: "text-foreground hover:bg-accent hover:text-accent-foreground active:bg-accent",
        danger:
          "bg-danger text-danger-foreground shadow-sm hover:bg-danger-hover active:bg-danger-hover",
      },
      size: {
        // 44 px at least everywhere: the app runs on loading-bay tablets (ER-01).
        md: "h-11 px-4 [&_svg]:size-4",
        // Dock mode: 56 px, works with gloves.
        lg: "h-14 px-6 text-base [&_svg]:size-6",
        icon: "size-11 [&_svg]:size-5",
        "icon-lg": "size-14 [&_svg]:size-6",
      },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

/** Props of {@link Button}: a native button, or its single child when `asChild` is set. */
export type ButtonProps = ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    /** Render the child (e.g. a link) with the button's styles; `type` and `loading` do not apply. */
    asChild?: boolean;
    /** Shows a spinner and ignores clicks; the button keeps its focus (not with `asChild`). */
    loading?: boolean;
  };

/**
 * The action button of the design system. An icon-only button (`size="icon"` or
 * `"icon-lg"`) needs an `aria-label`.
 *
 * @param props - Button props, `variant`, `size`, `asChild` and `loading`.
 * @returns The styled button.
 */
export function Button({
  className,
  variant,
  size,
  asChild = false,
  loading = false,
  type,
  onClick,
  children,
  ...props
}: ButtonProps) {
  const classes = cn(buttonVariants({ variant, size }), className);
  if (asChild) {
    return (
      <Slot.Root className={classes} {...(onClick ? { onClick } : {})} {...props}>
        {children}
      </Slot.Root>
    );
  }
  // A plain button, not a form submit, unless the caller asks for one. While loading it is
  // aria-disabled, not disabled: a disabled button would lose the keyboard focus.
  return (
    <button
      {...props}
      type={type ?? "button"}
      className={classes}
      {...(loading ? { "aria-disabled": true, "aria-busy": true } : {})}
      onClick={(event) => {
        if (loading) {
          event.preventDefault();
          return;
        }
        onClick?.(event);
      }}
    >
      {loading && (
        <LoaderCircle aria-hidden="true" className="animate-spin motion-reduce:animate-none" />
      )}
      {/* An icon button has room for one icon: the spinner replaces it. */}
      {!(loading && (size === "icon" || size === "icon-lg")) && children}
    </button>
  );
}
