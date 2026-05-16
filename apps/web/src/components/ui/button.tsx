import * as React from 'react';
import { cva, type VariantProps } from 'class-variance-authority';
import { Loader2 } from 'lucide-react';

import { cn } from '../../lib/cn';

/**
 * shadcn-style Button. Variants follow PRD §9.2.6:
 *  - default: accent green (primary action)
 *  - secondary: white/raised surface + strong border
 *  - ghost: text-only, hover bg-subtle
 *  - outline: transparent + border
 *  - destructive: danger
 *  - link: inline text link
 */
export const buttonVariants = cva(
  [
    'inline-flex items-center justify-center gap-2 whitespace-nowrap',
    'rounded-md text-sm font-medium select-none',
    'transition-colors duration-base ease-standard',
    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 focus-visible:ring-offset-1',
    'disabled:pointer-events-none disabled:opacity-50',
    '[&_svg]:size-4 [&_svg]:shrink-0',
  ].join(' '),
  {
    variants: {
      variant: {
        default: 'bg-accent text-accent-fg hover:bg-accent-hover active:bg-accent-pressed',
        secondary:
          'bg-surface text-fg border border-border-strong hover:bg-bg-subtle',
        ghost: 'bg-transparent text-fg hover:bg-bg-subtle',
        outline:
          'bg-transparent text-fg border border-border hover:bg-bg-subtle hover:border-border-strong',
        destructive: 'bg-danger text-white hover:bg-danger/90',
        link: 'bg-transparent text-accent underline-offset-4 hover:underline p-0 h-auto',
      },
      size: {
        sm: 'h-8 px-3 text-xs',
        md: 'h-10 px-4',
        lg: 'h-11 px-6 text-base',
        icon: 'h-10 w-10 p-0',
      },
    },
    defaultVariants: {
      variant: 'default',
      size: 'md',
    },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  /** When true, renders a spinner and disables the button. */
  loading?: boolean;
  /** Optional leading icon (lucide-react component). */
  leftIcon?: React.ReactNode;
  /** Optional trailing icon. */
  rightIcon?: React.ReactNode;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    { className, variant, size, loading, leftIcon, rightIcon, children, disabled, ...props },
    ref,
  ) => {
    return (
      <button
        ref={ref}
        className={cn(buttonVariants({ variant, size }), className)}
        disabled={disabled || loading}
        {...props}
      >
        {loading ? <Loader2 className="animate-spin" /> : leftIcon}
        {children}
        {!loading && rightIcon}
      </button>
    );
  },
);
Button.displayName = 'Button';
