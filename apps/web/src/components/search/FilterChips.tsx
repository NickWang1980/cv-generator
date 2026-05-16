/**
 * FilterChips — chip row rendered above the SearchTable.
 *
 * The chip API is intentionally tiny: pass a list of `{ id, label, active }`
 * descriptors and an `onToggle` callback. The right-aligned slot is reserved
 * for the sort chip (an inverted button that opens a dropdown).
 *
 * Active chip uses the accent-soft tokens to match PRD §9.2.6 selected-state.
 */
import * as React from 'react';
import { X } from 'lucide-react';

import { cn } from '@/lib/cn';

export interface FilterChip {
  id: string;
  label: React.ReactNode;
  active?: boolean;
  /** Show an "x" affordance to clear this chip. */
  clearable?: boolean;
}

export interface FilterChipsProps {
  chips: FilterChip[];
  onToggle?: (id: string) => void;
  onClear?: (id: string) => void;
  /** Right-aligned slot (typically the sort chip). */
  rightSlot?: React.ReactNode;
  className?: string;
}

export default function FilterChips({
  chips,
  onToggle,
  onClear,
  rightSlot,
  className,
}: FilterChipsProps) {
  return (
    <div
      className={cn(
        'flex flex-wrap items-center gap-2',
        'rounded-md border border-border bg-surface p-2',
        className,
      )}
    >
      <div className="flex flex-wrap items-center gap-2 flex-1 min-w-0">
        {chips.map((chip) => (
          <button
            type="button"
            key={chip.id}
            onClick={() => onToggle?.(chip.id)}
            className={cn(
              'inline-flex items-center gap-1 rounded-pill px-2.5 py-1',
              'text-xs font-medium',
              'transition-colors duration-fast ease-standard',
              'focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/40',
              chip.active
                ? 'bg-accent-soft text-accent-soft-fg'
                : 'bg-bg-subtle text-fg-secondary hover:bg-bg-subtle/80 hover:text-fg',
            )}
            aria-pressed={chip.active}
          >
            <span>{chip.label}</span>
            {chip.active && chip.clearable ? (
              <span
                role="button"
                tabIndex={0}
                aria-label="Clear filter"
                onClick={(e) => {
                  e.stopPropagation();
                  onClear?.(chip.id);
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onClear?.(chip.id);
                  }
                }}
                className="inline-flex h-4 w-4 items-center justify-center rounded-full hover:bg-accent/20"
              >
                <X className="h-3 w-3" />
              </span>
            ) : null}
          </button>
        ))}
      </div>
      {rightSlot ? <div className="ml-auto shrink-0">{rightSlot}</div> : null}
    </div>
  );
}
