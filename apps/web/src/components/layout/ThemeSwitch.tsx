/**
 * ThemeSwitch — pill button cycling system → light → dark → system.
 *
 * Reads/writes `preferences.theme` and calls `applyTheme(...)` so the
 * <html data-theme> attribute is updated immediately. The pill uses the
 * accent-soft tokens to match the PRD §19.1 top-bar styling.
 */
import * as React from 'react';
import { Moon, Sun, SunMoon } from 'lucide-react';

import { applyTheme } from '@/lib/theme';
import type { ThemeMode } from '@/lib/types';
import { cn } from '@/lib/cn';
import { usePreferencesStore } from '@/stores/preferences';

const ORDER: ThemeMode[] = ['system', 'light', 'dark'];

const LABEL: Record<ThemeMode, string> = {
  system: 'System',
  light: 'Light',
  dark: 'Dark',
};

const ICON: Record<ThemeMode, React.ComponentType<{ className?: string }>> = {
  system: SunMoon,
  light: Sun,
  dark: Moon,
};

export interface ThemeSwitchProps {
  className?: string;
}

export default function ThemeSwitch({ className }: ThemeSwitchProps) {
  const theme = usePreferencesStore((s) => s.theme);
  const setPrefs = usePreferencesStore((s) => s.set);

  const handleClick = React.useCallback(() => {
    const idx = ORDER.indexOf(theme);
    const next = ORDER[(idx + 1) % ORDER.length];
    setPrefs({ theme: next });
    applyTheme(next);
  }, [theme, setPrefs]);

  const Icon = ICON[theme] ?? SunMoon;

  return (
    <button
      type="button"
      onClick={handleClick}
      aria-label={`Theme: ${LABEL[theme]}. Click to cycle.`}
      title={`Theme: ${LABEL[theme]}`}
      className={cn(
        'inline-flex items-center gap-1.5 rounded-pill px-2.5 py-1',
        'text-xs font-medium',
        'bg-accent-soft text-accent-soft-fg',
        'hover:bg-accent-soft/80',
        'focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/40',
        'transition-colors duration-fast ease-standard',
        className,
      )}
    >
      <Icon className="h-3.5 w-3.5" />
      <span>{LABEL[theme]}</span>
    </button>
  );
}
