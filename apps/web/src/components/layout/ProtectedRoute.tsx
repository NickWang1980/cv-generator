/**
 * ProtectedRoute — auth gate for the router.
 *
 * - Bounces unauthenticated users to /login (preserving `?next=`).
 * - If the signed-in user has the `must_change_password` flag set, forces
 *   a redirect to /settings/password (PRD §6.5.2).
 * - Optionally enforces a permission code via the `requirePermission` prop.
 */
import * as React from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';

import { isAuthenticated } from '@/lib/auth';
import { useAuthStore } from '@/stores/auth';

export interface ProtectedRouteProps {
  /** Child route element. If omitted, renders `<Outlet />`. */
  children?: React.ReactNode;
  /** Optional permission code to gate the route. */
  requirePermission?: string;
}

export default function ProtectedRoute({
  children,
  requirePermission,
}: ProtectedRouteProps) {
  const location = useLocation();
  const user = useAuthStore((s) => s.user);
  const hasPermission = useAuthStore((s) => s.hasPermission);

  if (!isAuthenticated()) {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }

  // PRD §6.5.2 — force password change before any other route.
  const mustChangePassword = Boolean(
    (user as unknown as { must_change_password?: boolean } | null)?.must_change_password,
  );
  if (mustChangePassword && location.pathname !== '/settings/password') {
    return <Navigate to="/settings/password" replace />;
  }

  if (requirePermission && !hasPermission(requirePermission)) {
    return <Navigate to="/" replace />;
  }

  return <>{children ?? <Outlet />}</>;
}
