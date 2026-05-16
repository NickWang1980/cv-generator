/**
 * Active profile store — the "selected profile" gate used by Search and
 * CV Studio (PRD §F3.1).
 *
 * Persisted to localStorage so the user's last selection survives reload.
 * The Profiles page calls `setActive(id)` when the user picks a profile;
 * Search/CV Studio read `activeProfileId` and bail if null.
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export interface ProfileState {
  activeProfileId: string | null;
  setActive: (id: string | null) => void;
}

const STORAGE_KEY = 'cvg.activeProfile';

export const useProfileStore = create<ProfileState>()(
  persist(
    (set) => ({
      activeProfileId: null,
      setActive(id) {
        set({ activeProfileId: id });
      },
    }),
    {
      name: STORAGE_KEY,
      partialize: (s) => ({ activeProfileId: s.activeProfileId }),
    },
  ),
);
