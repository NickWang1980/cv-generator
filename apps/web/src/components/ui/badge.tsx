import * as React from 'react';
import { cva, type VariantProps } from 'class-variance-authority';

import { cn } from '../../lib/cn';

/** Status badge — *-soft variants use the soft tokens (15% alpha) per PRD §9.2.6. */
export const badgeVariants = cva(
  'inline-flex items-center rounded-pill px-2.5 py-0.5 text-xs font-medium transition-colors',
  {
    variants: {
      variant: {
        'accent-soft': 'bg-accent-soft text-accent-soft-fg',
        'success-soft': 'bg-success-soft text-success',
        'warning-soft': 'bg-warning-soft text-warning',
        'danger-soft': 'bg-danger-soft text-danger',
        'info-soft': 'bg-info-soft text-info',
        neutral: 'bg-bg-subtle text-fg-secondary border border-border',
        outline: 'border border-border text-fg',
      },
    },
    defaultVariants: { variant: 'neutral' },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export const Badge = React.forwardRef<HTMLSpanElement, BadgeProps>(
  ({ className, variant, ...props }, ref) => (
    <span
      ref={ref}
      className={cn(badgeVariants({ variant }), className)}
      {...props}
    />
  ),
);
Badge.displayName = 'Badge';
