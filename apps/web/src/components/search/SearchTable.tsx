/**
 * SearchTable — the Matrix Job Search results table (PRD §9.3, §19.1).
 *
 * Columns: Job Title · Company · Brief JD · Key Skills · Match %.
 * Default sort: match_score DESC. Per-row actions: Star, Hide, Generate CV,
 * Apply. The table is "windowed" — we render at most 200 rows at a time and
 * page the rest via the API. This is simpler than full virtualisation and
 * keeps the dependency list tight for v1.
 *
 * Filter chips above the table are owned by the parent page; this component
 * only emits row-action events.
 */
import * as React from 'react';
import {
  Briefcase,
  EyeOff,
  FileText,
  Send,
  Star,
  StarOff,
} from 'lucide-react';

import {
  Button,
  Checkbox,
  Table,
  Tbody,
  Td,
  Th,
  Thead,
  Tr,
} from '@/components/ui';
import { cn } from '@/lib/cn';
import type { SearchResult } from '@/lib/types';

import MatchPill from './MatchPill';

export type SearchRowAction = 'star' | 'hide' | 'generate-cv' | 'apply';

export interface SearchTableProps {
  results: SearchResult[];
  selectedIds?: Set<string>;
  loading?: boolean;
  /** Called when the user clicks a row body (opens JD drawer). */
  onRowClick?: (row: SearchResult) => void;
  /** Per-row action handler. */
  onAction?: (action: SearchRowAction, row: SearchResult) => void;
  onSelectionChange?: (selected: Set<string>) => void;
  /** Optional bulk-action toolbar slot (renders only when ≥1 row selected). */
  bulkActions?: React.ReactNode;
  /** Optional empty-state slot. */
  empty?: React.ReactNode;
  className?: string;
}

export default function SearchTable({
  results,
  selectedIds,
  loading,
  onRowClick,
  onAction,
  onSelectionChange,
  bulkActions,
  empty,
  className,
}: SearchTableProps) {
  const selected = selectedIds ?? new Set<string>();

  const toggleAll = (checked: boolean) => {
    const next = new Set<string>();
    if (checked) results.forEach((r) => next.add(r.id));
    onSelectionChange?.(next);
  };

  const toggleOne = (id: string, checked: boolean) => {
    const next = new Set(selected);
    if (checked) next.add(id);
    else next.delete(id);
    onSelectionChange?.(next);
  };

  const allChecked = results.length > 0 && results.every((r) => selected.has(r.id));
  const someChecked = !allChecked && results.some((r) => selected.has(r.id));

  return (
    <div className={cn('space-y-2', className)}>
      {selected.size > 0 && bulkActions ? (
        <div className="flex items-center justify-between rounded-md border border-border bg-accent-soft px-3 py-2">
          <span className="text-xs text-accent-soft-fg font-medium">
            {selected.size} selected
          </span>
          <div className="flex items-center gap-2">{bulkActions}</div>
        </div>
      ) : null}

      <Table>
        <Thead>
          <Tr>
            <Th className="w-10">
              <Checkbox
                checked={allChecked}
                indeterminate={someChecked}
                onChange={(e) => toggleAll((e.target as HTMLInputElement).checked)}
                aria-label="Select all"
              />
            </Th>
            <Th>Job title</Th>
            <Th>Company</Th>
            <Th className="hidden lg:table-cell">Brief JD</Th>
            <Th className="hidden md:table-cell">Key skills</Th>
            <Th className="w-24 text-right">Match</Th>
            <Th className="w-44 text-right">Actions</Th>
          </Tr>
        </Thead>
        <Tbody>
          {loading && results.length === 0 ? (
            <Tr>
              <Td colSpan={7} className="py-10 text-center text-fg-muted text-sm">
                Loading results…
              </Td>
            </Tr>
          ) : results.length === 0 ? (
            <Tr>
              <Td colSpan={7} className="py-10 text-center">
                {empty ?? (
                  <span className="text-fg-muted text-sm">No results yet.</span>
                )}
              </Td>
            </Tr>
          ) : (
            results.map((row) => {
              const skills = row.key_skills_json ?? [];
              const isSelected = selected.has(row.id);
              return (
                <Tr
                  key={row.id}
                  data-state={isSelected ? 'selected' : undefined}
                  onClick={() => onRowClick?.(row)}
                  className="cursor-pointer"
                >
                  <Td
                    className="w-10"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <Checkbox
                      checked={isSelected}
                      onChange={(e) =>
                        toggleOne(row.id, (e.target as HTMLInputElement).checked)
                      }
                      aria-label={`Select ${row.job_title}`}
                    />
                  </Td>
                  <Td>
                    <div className="font-medium text-fg line-clamp-1">
                      {row.job_title}
                    </div>
                    {row.location ? (
                      <div className="text-xs text-fg-secondary line-clamp-1">
                        {row.location}
                      </div>
                    ) : null}
                  </Td>
                  <Td>
                    <div className="text-sm text-fg line-clamp-1">
                      {row.company ?? '—'}
                    </div>
                  </Td>
                  <Td className="hidden lg:table-cell max-w-xs">
                    <p className="text-xs text-fg-secondary line-clamp-2">
                      {row.brief_jd ?? ''}
                    </p>
                  </Td>
                  <Td className="hidden md:table-cell max-w-[14rem]">
                    <div className="flex flex-wrap gap-1">
                      {skills.slice(0, 4).map((s) => (
                        <span
                          key={s}
                          className="inline-flex items-center rounded-pill bg-bg-subtle px-2 py-0.5 text-[11px] text-fg-secondary"
                        >
                          {s}
                        </span>
                      ))}
                      {skills.length > 4 ? (
                        <span className="text-[11px] text-fg-muted">
                          +{skills.length - 4}
                        </span>
                      ) : null}
                    </div>
                  </Td>
                  <Td className="text-right">
                    <MatchPill score={row.match_score} />
                  </Td>
                  <Td
                    className="text-right"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <div className="flex items-center justify-end gap-1">
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={row.is_starred ? 'Unstar' : 'Star'}
                        onClick={() => onAction?.('star', row)}
                        className="h-8 w-8"
                      >
                        {row.is_starred ? (
                          <Star className="h-4 w-4 fill-warning text-warning" />
                        ) : (
                          <StarOff className="h-4 w-4" />
                        )}
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label="Hide"
                        onClick={() => onAction?.('hide', row)}
                        className="h-8 w-8"
                      >
                        <EyeOff className="h-4 w-4" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        leftIcon={<FileText className="h-3.5 w-3.5" />}
                        onClick={() => onAction?.('generate-cv', row)}
                      >
                        CV
                      </Button>
                      <Button
                        variant="default"
                        size="sm"
                        leftIcon={<Send className="h-3.5 w-3.5" />}
                        onClick={() => onAction?.('apply', row)}
                      >
                        Apply
                      </Button>
                      <span className="sr-only">
                        <Briefcase />
                      </span>
                    </div>
                  </Td>
                </Tr>
              );
            })
          )}
        </Tbody>
      </Table>
    </div>
  );
}
