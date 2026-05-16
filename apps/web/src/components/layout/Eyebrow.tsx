/**
 * Eyebrow — tiny uppercase label rendered above a section title.
 *
 * Matches PRD §9.2.1: 11 px, 0.1 em letter-spacing, muted text colour.
 * The `eyebrow` class lives in `globals.css` so the visual contract is
 * shared with any page that wants to hand-roll a section header.
 */
import * as React from 'react';

import { cn } from '@/lib/cn';

export interface EyebrowProps extends React.HTMLAttributes<HTMLParagraphElement> {
  children: React.ReactNode;
}

export default function Eyebrow({ className, children, ...props }: EyebrowProps) {
  return (
    <p className={cn('eyebrow', className)} {...props}>
      {children}
    </p>
  );
}
