import * as React from 'react';

import { cn } from '../../lib/cn';

export type TextareaProps = React.TextareaHTMLAttributes<HTMLTextAreaElement>;

export const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ className, ...props }, ref) => {
    return (
      <textarea
        ref={ref}
        className={cn(
          'flex min-h-[80px] w-full rounded-md',
          'bg-surface dark:bg-surface-sunken',
          'border border-border px-3 py-2 text-sm text-fg',
          'placeholder:text-fg-muted',
          'transition-colors duration-fast ease-standard',
          'focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/30',
          'disabled:cursor-not-allowed disabled:opacity-50',
          'resize-y',
          className,
        )}
        {...props}
      />
    );
  },
);
Textarea.displayName = 'Textarea';
