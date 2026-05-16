/**
 * User preferences store.
 *
 * Persists to localStorage immediately for offline-first UX, then fires
 * a PATCH /settings (debounced inside the caller via the API hook).
 * Falls back to defaults that match PRD §6.5 (auto-apply timeout, etc.).
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import { settings as settingsApi } from '../lib/api';
import type { ThemeMode } from '../lib/types';

export interface PreferencesState {
  theme: ThemeMode;
  defaultProfileId: string | null;
  locale: string;
  autoApplyConfirm: boolean;
  captchaWaitTimeoutMs: number;
  headedMode: boolean;
  /** True while an in-flight PATCH /settings is pending. */
  syncing: boolean;
  lastSyncError: string | null;

  set: (patch: Partial<Omit<PreferencesState, 'set' | 'syncing' | 'lastSyncError'>>) => void;
  /** Hydrate from /settings (called once after login). */
  hydrateFromServer: () => Promise<void>;
}

const STORAGE_KEY = 'cvg.preferences';

export const usePreferencesStore = create<PreferencesState>()(
  persist(
    (set, get) => ({
      theme: 'system',
      defaultProfileId: null,
      locale: 'en-US',
      autoApplyConfirm: true,
      captchaWaitTimeoutMs: 120_000,
      headedMode: false,
      syncing: false,
      lastSyncError: null,

      set(patch) {
        const current = get();
        const next = { ...current, ...patch };
        set(patch);

        // Fire-and-forget sync. We don't await — UI stays responsive.
        set({ syncing: true, lastSyncError: null });
        settingsApi
          .update({
            theme: next.theme,
            default_profile_id: next.defaultProfileId ?? undefined,
            locale: next.locale,
            auto_apply_confirm: next.autoApplyConfirm,
            captcha_wait_timeout_ms: next.captchaWaitTimeoutMs,
            headed_mode: next.headedMode,
          })
          .then(() => set({ syncing: false }))
          .catch((err: unknown) =>
            set({
              syncing: false,
              lastSyncError:
                err instanceof Error ? err.message : 'Failed to sync preferences',
            }),
          );
      },

      async hydrateFromServer() {
        try {
          const remote = await settingsApi.get();
          set({
            theme: remote.theme ?? get().theme,
            defaultProfileId: remote.default_profile_id ?? get().defaultProfileId,
            locale: remote.locale ?? get().locale,
            autoApplyConfirm: remote.auto_apply_confirm ?? get().autoApplyConfirm,
            captchaWaitTimeoutMs:
              remote.captcha_wait_timeout_ms ?? get().captchaWaitTimeoutMs,
            headedMode: remote.headed_mode ?? get().headedMode,
          });
        } catch (err) {
          set({
            lastSyncError:
              err instanceof Error ? err.message : 'Failed to load preferences',
          });
        }
      },
    }),
    {
      name: STORAGE_KEY,
      partialize: (s) => ({
        theme: s.theme,
        defaultProfileId: s.defaultProfileId,
        locale: s.locale,
        autoApplyConfirm: s.autoApplyConfirm,
        captchaWaitTimeoutMs: s.captchaWaitTimeoutMs,
        headedMode: s.headedMode,
      }),
    },
  ),
);
