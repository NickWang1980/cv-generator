import * as React from 'react';

import { cn } from '../../lib/cn';

/** Lightweight pulsing skeleton used during loading states. */
export function Skeleton({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        'animate-pulse rounded-md bg-bg-subtle dark:bg-surface-raised',
        className,
      )}
      {...props}
    />
  );
}
