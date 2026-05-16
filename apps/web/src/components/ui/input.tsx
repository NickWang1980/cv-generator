import * as React from 'react';

import { cn } from '../../lib/cn';

/**
 * Styled input — PRD §9.2.6:
 *  Light: bg-white border-[--border], focus border accent + ring
 *  Dark:  bg-[--surface-sunken] border-[--border], focus border accent + ring
 *
 * Background uses `bg-surface` in light (mapped to #ffffff via CSS var)
 * and `bg-surface-sunken` in dark; both are theme-token driven.
 */
export type InputProps = React.InputHTMLAttributes<HTMLInputElement>;

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, type = 'text', ...props }, ref) => {
    return (
      <input
        ref={ref}
        type={type}
        className={cn(
          'flex h-10 w-full rounded-md',
          'bg-surface dark:bg-surface-sunken',
          'border border-border px-3 py-2 text-sm text-fg',
          'placeholder:text-fg-muted',
          'transition-colors duration-fast ease-standard',
          'file:border-0 file:bg-transparent file:text-sm file:font-medium',
          'focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/30',
          'disabled:cursor-not-allowed disabled:opacity-50',
          className,
        )}
        {...props}
      />
    );
  },
);
Input.displayName = 'Input';
