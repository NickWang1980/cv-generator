/**
 * MainLayout — top-level chrome for every authenticated page.
 *
 * Renders the fixed TopBar, the sticky SideNav rail, and a centered content
 * column at max-width 1280 px per PRD §19.1. Accepts either `children`
 * (when used as a wrapper) or relies on react-router's `<Outlet />` when
 * mounted as a route element.
 */
import * as React from 'react';
import { Outlet } from 'react-router-dom';

import { cn } from '@/lib/cn';

import SideNav from './SideNav';
import TopBar from './TopBar';

export interface MainLayoutProps {
  children?: React.ReactNode;
  /** Optional right-side rail / drawer content rendered next to the main column. */
  rightRail?: React.ReactNode;
  className?: string;
}

export default function MainLayout({ children, rightRail, className }: MainLayoutProps) {
  return (
    <div className={cn('min-h-screen bg-bg-subtle text-fg flex flex-col', className)}>
      <TopBar />
      <div className="flex flex-1 min-h-0">
        <SideNav />
        <main className="flex-1 min-w-0">
          <div className="max-w-[1280px] mx-auto px-6 py-8">
            {children ?? <Outlet />}
          </div>
        </main>
        {rightRail ? <aside className="hidden xl:block w-[360px] shrink-0">{rightRail}</aside> : null}
      </div>
    </div>
  );
}
