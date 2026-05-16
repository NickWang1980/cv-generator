/**
 * Auth store — single source of truth for the signed-in user.
 *
 * Hydrates from localStorage on boot so a page reload keeps the user
 * logged in. The store also owns `permissions` so RBAC checks
 * (`hasPermission('profile.read')`) stay in one place.
 */
import { create } from 'zustand';

import { auth as authApi, me as meApi } from '../lib/api';
import {
  clearTokens,
  getAccessToken,
  getRefreshToken,
  setTokens,
} from '../lib/auth';
import type { Permission, Role, Tenant, User } from '../lib/types';

export interface AuthState {
  user: User | null;
  tenant: Tenant | null;
  roles: Role[];
  permissions: string[]; // permission codes, e.g. 'profile.read'
  accessToken: string | null;
  refreshToken: string | null;
  loading: boolean;
  error: string | null;

  /** POST /auth/login then GET /me. Throws on failure. */
  login: (username: string, password: string) => Promise<void>;
  /** POST /auth/logout then clear local state. */
  logout: () => Promise<void>;
  /** Re-fetch /me without changing tokens. */
  refresh: () => Promise<void>;
  /** Manually set the user (used after profile updates). */
  setUser: (user: User) => void;
  /** Permission check — accepts plain code strings. */
  hasPermission: (code: string) => boolean;
  /** Set permissions list directly (used by tests / impersonation). */
  setPermissions: (codes: string[] | Permission[]) => void;
}

export const useAuthStore = create<AuthState>((set, get) => ({
  user: null,
  tenant: null,
  roles: [],
  permissions: [],
  accessToken: getAccessToken(),
  refreshToken: getRefreshToken(),
  loading: false,
  error: null,

  async login(username, password) {
    set({ loading: true, error: null });
    try {
      const tokens = await authApi.login({ username, password });
      setTokens(tokens.access_token, tokens.refresh_token);
      set({
        accessToken: tokens.access_token,
        refreshToken: tokens.refresh_token,
      });
      const me = await meApi.get();
      set({
        user: me.user,
        tenant: me.tenant,
        roles: me.roles,
        permissions: me.permissions,
        loading: false,
      });
    } catch (err) {
      set({
        loading: false,
        error: err instanceof Error ? err.message : 'Login failed',
      });
      throw err;
    }
  },

  async logout() {
    try {
      await authApi.logout();
    } catch {
      /* fire-and-forget; clear local state regardless */
    }
    clearTokens();
    set({
      user: null,
      tenant: null,
      roles: [],
      permissions: [],
      accessToken: null,
      refreshToken: null,
    });
  },

  async refresh() {
    set({ loading: true, error: null });
    try {
      const me = await meApi.get();
      set({
        user: me.user,
        tenant: me.tenant,
        roles: me.roles,
        permissions: me.permissions,
        loading: false,
      });
    } catch (err) {
      set({
        loading: false,
        error: err instanceof Error ? err.message : 'Failed to load /me',
      });
    }
  },

  setUser(user) {
    set({ user });
  },

  hasPermission(code) {
    const { user, permissions } = get();
    if (user?.is_platform_admin) return true;
    return permissions.includes(code);
  },

  setPermissions(codes) {
    const list = Array.isArray(codes)
      ? codes.map((c) => (typeof c === 'string' ? c : c.code))
      : [];
    set({ permissions: list });
  },
}));
