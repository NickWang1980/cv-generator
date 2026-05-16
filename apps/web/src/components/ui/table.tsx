import * as React from 'react';

import { cn } from '../../lib/cn';

/**
 * Headless table primitives — PRD §9.2.6:
 *  Light: header bg-bg-subtle, row hover bg-bg-subtle.
 *  Dark:  header bg-surface-raised, hover bg-surface-raised.
 *  Row height 56 px desktop (44 px compact via `data-compact`).
 */

export const Table = React.forwardRef<
  HTMLTableElement,
  React.HTMLAttributes<HTMLTableElement>
>(({ className, ...props }, ref) => (
  <div className="relative w-full overflow-auto">
    <table
      ref={ref}
      className={cn('w-full caption-bottom text-sm tabular', className)}
      {...props}
    />
  </div>
));
Table.displayName = 'Table';

export const Thead = React.forwardRef<
  HTMLTableSectionElement,
  React.HTMLAttributes<HTMLTableSectionElement>
>(({ className, ...props }, ref) => (
  <thead
    ref={ref}
    className={cn(
      'bg-bg-subtle dark:bg-surface-raised',
      'text-xs font-semibold uppercase tracking-wide text-fg-secondary',
      '[&_tr]:border-b [&_tr]:border-border',
      className,
    )}
    {...props}
  />
));
Thead.displayName = 'Thead';

export const Tbody = React.forwardRef<
  HTMLTableSectionElement,
  React.HTMLAttributes<HTMLTableSectionElement>
>(({ className, ...props }, ref) => (
  <tbody
    ref={ref}
    className={cn('[&_tr:last-child]:border-0', className)}
    {...props}
  />
));
Tbody.displayName = 'Tbody';

export const Tfoot = React.forwardRef<
  HTMLTableSectionElement,
  React.HTMLAttributes<HTMLTableSectionElement>
>(({ className, ...props }, ref) => (
  <tfoot
    ref={ref}
    className={cn(
      'border-t border-border bg-bg-subtle font-medium',
      className,
    )}
    {...props}
  />
));
Tfoot.displayName = 'Tfoot';

export interface TrProps extends React.HTMLAttributes<HTMLTableRowElement> {
  /** When true, sets row height to 44 px (default 56 px). */
  compact?: boolean;
}

export const Tr = React.forwardRef<HTMLTableRowElement, TrProps>(
  ({ className, compact, ...props }, ref) => (
    <tr
      ref={ref}
      data-compact={compact ? 'true' : undefined}
      className={cn(
        'border-b border-border transition-colors',
        compact ? 'h-11' : 'h-14',
        'hover:bg-bg-subtle dark:hover:bg-surface-raised',
        'data-[state=selected]:bg-bg-subtle',
        className,
      )}
      {...props}
    />
  ),
);
Tr.displayName = 'Tr';

export const Th = React.forwardRef<
  HTMLTableCellElement,
  React.ThHTMLAttributes<HTMLTableCellElement>
>(({ className, ...props }, ref) => (
  <th
    ref={ref}
    className={cn(
      'h-10 px-3 text-left align-middle font-semibold',
      '[&:has([role=checkbox])]:pr-0',
      className,
    )}
    {...props}
  />
));
Th.displayName = 'Th';

export const Td = React.forwardRef<
  HTMLTableCellElement,
  React.TdHTMLAttributes<HTMLTableCellElement>
>(({ className, ...props }, ref) => (
  <td
    ref={ref}
    className={cn(
      'px-3 align-middle',
      '[&:has([role=checkbox])]:pr-0',
      className,
    )}
    {...props}
  />
));
Td.displayName = 'Td';

export const TableCaption = React.forwardRef<
  HTMLTableCaptionElement,
  React.HTMLAttributes<HTMLTableCaptionElement>
>(({ className, ...props }, ref) => (
  <caption
    ref={ref}
    className={cn('mt-4 text-sm text-fg-muted', className)}
    {...props}
  />
));
TableCaption.displayName = 'TableCaption';
