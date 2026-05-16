/**
 * PageHeader — eyebrow + title + subtitle + optional action slot.
 *
 * Renders the canonical hero block used at the top of every page (PRD §9.2.1).
 * Pages compose this with `<MainLayout>` so the visual rhythm is consistent.
 */
import * as React from 'react';

import { cn } from '@/lib/cn';

import Eyebrow from './Eyebrow';

export interface PageHeaderProps {
  eyebrow?: React.ReactNode;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  /** Right-aligned action slot (e.g. "Re-run search" button). */
  actions?: React.ReactNode;
  className?: string;
}

export default function PageHeader({
  eyebrow,
  title,
  subtitle,
  actions,
  className,
}: PageHeaderProps) {
  return (
    <header className={cn('mb-6 flex items-start justify-between gap-4', className)}>
      <div className="min-w-0 flex-1">
        {eyebrow ? <Eyebrow>{eyebrow}</Eyebrow> : null}
        <h1 className="mt-1 text-2xl font-bold tracking-tight text-fg">{title}</h1>
        {subtitle ? (
          <p className="mt-1 text-sm text-fg-secondary">{subtitle}</p>
        ) : null}
      </div>
      {actions ? <div className="shrink-0 flex items-center gap-2">{actions}</div> : null}
    </header>
  );
}
