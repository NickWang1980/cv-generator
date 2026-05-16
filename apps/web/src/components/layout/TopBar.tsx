/**
 * TopBar — global header per PRD §19.1.
 *
 * Layout (height 56 px):
 *   [CV logo mark] [OPENJOBSPREDATOR wordmark] ............................. [ThemeSwitch] [Profile: <name>] [Avatar]
 *
 * The left logo mark is a 24 px rounded-square in `bg-accent` with the
 * letters "CV" centered in white. The wordmark to its right is uppercase,
 * weight 700, with 0.06 em letter-spacing.
 */
import * as React from 'react';

import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui';
import { cn } from '@/lib/cn';
import { useAuthStore } from '@/stores/auth';
import { useProfileStore } from '@/stores/profile';

import ThemeSwitch from './ThemeSwitch';

export interface TopBarProps {
  className?: string;
  /** Optional override for the active profile name (used by previews). */
  activeProfileName?: string;
}

export default function TopBar({ className, activeProfileName }: TopBarProps) {
  const user = useAuthStore((s) => s.user);
  const activeProfileId = useProfileStore((s) => s.activeProfileId);

  const initials = React.useMemo(() => {
    const name = user?.display_name || user?.username || user?.email || '';
    if (!name) return 'U';
    const parts = name.trim().split(/\s+/);
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  }, [user]);

  const profileLabel = activeProfileName ?? (activeProfileId ? activeProfileId.slice(0, 8) : 'None');

  return (
    <header
      className={cn(
        'h-14 shrink-0 bg-surface border-b border-border',
        'flex items-center justify-between px-4 sm:px-6',
        'sticky top-0 z-40',
        className,
      )}
    >
      <div className="flex items-center gap-3">
        {/* CV logo mark — 24 px rounded square */}
        <div
          aria-hidden="true"
          className={cn(
            'h-6 w-6 rounded-md bg-accent text-white',
            'flex items-center justify-center',
            'text-[10px] font-bold tracking-wide',
          )}
        >
          CV
        </div>
        <span
          className="text-sm font-bold uppercase text-fg"
          style={{ letterSpacing: '0.06em' }}
        >
          openJobsPredator
        </span>
      </div>

      <div className="flex items-center gap-3">
        <ThemeSwitch />
        <span className="hidden sm:inline text-xs text-fg-secondary">
          Profile: <span className="font-medium text-fg">{profileLabel}</span>
        </span>
        <Avatar className="h-[26px] w-[26px]">
          <AvatarImage alt={user?.display_name ?? user?.username ?? 'User'} />
          <AvatarFallback>{initials}</AvatarFallback>
        </Avatar>
      </div>
    </header>
  );
}
