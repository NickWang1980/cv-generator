/**
 * SideNav — primary vertical navigation (PRD §9.1 / §19.1).
 *
 * Rail width 240 px on >= md screens; collapses to icon-only on smaller
 * viewports. The Admin link is gated by `is_platform_admin` or the
 * `tenant.manage` permission code.
 */
import * as React from 'react';
import { NavLink } from 'react-router-dom';
import {
  Briefcase,
  LayoutDashboard,
  Search,
  Settings,
  Shield,
  Users,
} from 'lucide-react';

import { cn } from '@/lib/cn';
import { useAuthStore } from '@/stores/auth';

interface NavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  /** When set, the link is gated by `useAuthStore.hasPermission(...)` or platform-admin. */
  permission?: string;
}

const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/profiles', label: 'Profiles', icon: Users },
  { to: '/search', label: 'Search', icon: Search },
  { to: '/applications', label: 'Applications', icon: Briefcase },
  { to: '/settings', label: 'Settings', icon: Settings },
  { to: '/admin', label: 'Admin', icon: Shield, permission: 'tenant.manage' },
];

export interface SideNavProps {
  className?: string;
}

export default function SideNav({ className }: SideNavProps) {
  const hasPermission = useAuthStore((s) => s.hasPermission);
  const user = useAuthStore((s) => s.user);

  const items = NAV_ITEMS.filter((item) => {
    if (!item.permission) return true;
    if (user?.is_platform_admin) return true;
    return hasPermission(item.permission);
  });

  return (
    <nav
      aria-label="Primary"
      className={cn(
        'shrink-0 border-r border-border bg-surface',
        'w-16 md:w-60',
        'py-4',
        className,
      )}
    >
      <ul className="flex flex-col gap-1 px-2">
        {items.map((item) => {
          const Icon = item.icon;
          return (
            <li key={item.to}>
              <NavLink
                to={item.to}
                end={item.to === '/'}
                className={({ isActive }) =>
                  cn(
                    'group flex items-center gap-3 rounded-md px-3 py-2 text-sm',
                    'transition-colors duration-fast ease-standard',
                    isActive
                      ? 'bg-accent-soft text-accent-soft-fg font-medium'
                      : 'text-fg-secondary hover:bg-bg-subtle hover:text-fg',
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span className="hidden md:inline">{item.label}</span>
              </NavLink>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
