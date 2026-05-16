/**
 * JobDrawer — right-side drawer showing the full JD for a result row.
 *
 * Triggered by clicking a row in `<SearchTable>`. The drawer renders:
 *   - Title, company, location, posted_at, salary
 *   - MatchPill + score breakdown (if present in match_explain_json)
 *   - Full JD (rendered as preformatted text — backend may pass HTML later)
 *   - Bottom action bar: "Generate CV" + "Apply"
 */
import * as React from 'react';
import { ExternalLink, FileText, Send, X } from 'lucide-react';

import { Button } from '@/components/ui';
import { cn } from '@/lib/cn';
import type { SearchResult } from '@/lib/types';

import MatchPill from './MatchPill';

export interface JobDrawerProps {
  result: SearchResult | null;
  onClose: () => void;
  onGenerateCV?: (row: SearchResult) => void;
  onApply?: (row: SearchResult) => void;
  className?: string;
}

export default function JobDrawer({
  result,
  onClose,
  onGenerateCV,
  onApply,
  className,
}: JobDrawerProps) {
  if (!result) return null;

  const explain = result.match_explain_json ?? null;

  return (
    <div className="fixed inset-0 z-40">
      <div
        aria-hidden
        className="absolute inset-0 bg-[var(--overlay)]"
        onClick={onClose}
      />
      <aside
        role="dialog"
        aria-label={result.job_title}
        className={cn(
          'absolute right-0 top-0 h-full w-full max-w-2xl',
          'bg-surface-raised border-l border-border shadow-lg',
          'flex flex-col',
          className,
        )}
      >
        <header className="flex items-start justify-between border-b border-border px-5 py-4 gap-4">
          <div className="min-w-0 flex-1">
            <h2 className="text-lg font-semibold leading-tight">{result.job_title}</h2>
            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-secondary">
              <span>{result.company ?? '—'}</span>
              {result.location ? <span>· {result.location}</span> : null}
              {result.employment_type ? <span>· {result.employment_type}</span> : null}
              {result.posted_at ? <span>· Posted {result.posted_at}</span> : null}
              {result.salary_text ? <span>· {result.salary_text}</span> : null}
            </div>
            <div className="mt-2">
              <MatchPill score={result.match_score} />
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded p-1 hover:bg-bg-subtle"
          >
            <X className="h-4 w-4" />
          </button>
        </header>

        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
          {explain ? (
            <section>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-fg-muted mb-2">
                Match breakdown
              </h3>
              <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                {(['skills', 'experience', 'education', 'location'] as const).map((k) => {
                  const v = (explain as Record<string, unknown>)[k];
                  if (typeof v !== 'number') return null;
                  return (
                    <div
                      key={k}
                      className="rounded-md border border-border bg-surface p-2"
                    >
                      <dt className="text-fg-muted capitalize">{k}</dt>
                      <dd className="font-bold tabular text-fg">{Math.round(v)}%</dd>
                    </div>
                  );
                })}
              </dl>
              {explain.notes ? (
                <p className="mt-2 text-xs text-fg-secondary">{explain.notes}</p>
              ) : null}
            </section>
          ) : null}

          {result.key_skills_json && result.key_skills_json.length > 0 ? (
            <section>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-fg-muted mb-2">
                Key skills
              </h3>
              <div className="flex flex-wrap gap-1.5">
                {result.key_skills_json.map((s) => (
                  <span
                    key={s}
                    className="inline-flex items-center rounded-pill bg-bg-subtle px-2 py-0.5 text-[11px] text-fg-secondary"
                  >
                    {s}
                  </span>
                ))}
              </div>
            </section>
          ) : null}

          <section>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-fg-muted mb-2">
              Job description
            </h3>
            <article className="prose prose-sm max-w-none text-sm leading-relaxed text-fg whitespace-pre-wrap">
              {result.full_jd ?? result.brief_jd ?? 'No description available.'}
            </article>
          </section>

          <a
            href={result.job_url}
            target="_blank"
            rel="noreferrer noopener"
            className="inline-flex items-center gap-1 text-xs text-accent hover:underline"
          >
            View original posting <ExternalLink className="h-3 w-3" />
          </a>
        </div>

        <footer className="border-t border-border px-5 py-3 flex justify-end gap-2">
          <Button
            variant="secondary"
            leftIcon={<FileText className="h-4 w-4" />}
            onClick={() => onGenerateCV?.(result)}
          >
            Generate CV
          </Button>
          <Button
            leftIcon={<Send className="h-4 w-4" />}
            onClick={() => onApply?.(result)}
          >
            Apply
          </Button>
        </footer>
      </aside>
    </div>
  );
}
