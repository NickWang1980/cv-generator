import * as React from 'react';
import { Check } from 'lucide-react';

import { cn } from '../../lib/cn';

export interface CheckboxProps
  extends Omit<React.InputHTMLAttributes<HTMLInputElement>, 'type'> {
  /** Controls indeterminate state (CSS doesn't expose this via attribute). */
  indeterminate?: boolean;
}

/**
 * Styled checkbox — wraps a native input for full a11y/forms support.
 * The native input is visually hidden but kept in the tab order; the
 * sibling box renders the visual state.
 */
export const Checkbox = React.forwardRef<HTMLInputElement, CheckboxProps>(
  ({ className, checked, indeterminate, disabled, ...props }, ref) => {
    const innerRef = React.useRef<HTMLInputElement>(null);
    React.useImperativeHandle(ref, () => innerRef.current as HTMLInputElement);

    React.useEffect(() => {
      if (innerRef.current) {
        innerRef.current.indeterminate = Boolean(indeterminate);
      }
    }, [indeterminate]);

    return (
      <label
        className={cn(
          'relative inline-flex h-4 w-4 cursor-pointer items-center justify-center',
          disabled && 'cursor-not-allowed opacity-50',
          className,
        )}
      >
        <input
          ref={innerRef}
          type="checkbox"
          checked={checked}
          disabled={disabled}
          className="peer sr-only"
          {...props}
        />
        <span
          className={cn(
            'flex h-4 w-4 items-center justify-center rounded border border-border-strong bg-surface',
            'transition-colors duration-fast ease-standard',
            'peer-checked:border-accent peer-checked:bg-accent peer-checked:text-accent-fg',
            'peer-focus-visible:ring-2 peer-focus-visible:ring-accent/40 peer-focus-visible:ring-offset-1',
            'peer-indeterminate:border-accent peer-indeterminate:bg-accent',
          )}
        >
          {indeterminate ? (
            <span className="block h-0.5 w-2 bg-accent-fg" />
          ) : checked ? (
            <Check className="h-3 w-3" strokeWidth={3} />
          ) : null}
        </span>
      </label>
    );
  },
);
Checkbox.displayName = 'Checkbox';
