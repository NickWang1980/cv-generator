/**
 * MatchPill — the colour-banded match % chip per PRD §19.1 lines 1300-1303.
 *
 * Bands (from `--score-*` tokens):
 *   excellent ≥ 85
 *   good      ≥ 70
 *   fair      ≥ 55
 *   poor      < 55
 *
 * Pill is fully rounded, weight 700, 12 px, tabular-nums. The background
 * uses a 15 % alpha tint of the band colour; the text uses the solid token.
 */
import * as React from 'react';

import { cn } from '@/lib/cn';

export type MatchBand = 'excellent' | 'good' | 'fair' | 'poor';

export function bandFor(score: number | null | undefined): MatchBand {
  const v = typeof score === 'number' ? score : 0;
  if (v >= 85) return 'excellent';
  if (v >= 70) return 'good';
  if (v >= 55) return 'fair';
  return 'poor';
}

export interface MatchPillProps {
  /** Score 0..100 (whole number). `null` renders as "—". */
  score: number | null | undefined;
  className?: string;
  /** Optional override of the displayed text (e.g. "84"). */
  label?: string;
}

export default function MatchPill({ score, className, label }: MatchPillProps) {
  const band = bandFor(score);
  const display =
    label ?? (typeof score === 'number' ? `${Math.round(score)}%` : '—');

  return (
    <span
      data-band={band}
      className={cn(
        'inline-flex items-center justify-center',
        'rounded-pill px-2 py-0.5',
        'text-[12px] font-bold tabular leading-none',
        // Background = score token at 15 % alpha; text = the solid score colour.
        'bg-[color:var(--score-band-bg)] text-[color:var(--score-band-fg)]',
        className,
      )}
      style={
        {
          // The CSS var() trick lets us pick the right token per band without
          // an inline conditional that defeats Tailwind purging.
          '--score-band-bg':
            band === 'excellent'
              ? 'color-mix(in srgb, var(--score-excellent) 15%, transparent)'
              : band === 'good'
                ? 'color-mix(in srgb, var(--score-good) 18%, transparent)'
                : band === 'fair'
                  ? 'color-mix(in srgb, var(--score-fair) 18%, transparent)'
                  : 'color-mix(in srgb, var(--score-poor) 18%, transparent)',
          '--score-band-fg':
            band === 'excellent'
              ? 'var(--score-excellent)'
              : band === 'good'
                ? 'var(--score-good)'
                : band === 'fair'
                  ? 'var(--score-fair)'
                  : 'var(--score-poor)',
        } as React.CSSProperties
      }
      aria-label={`Match score ${display}`}
    >
      {display}
    </span>
  );
}
