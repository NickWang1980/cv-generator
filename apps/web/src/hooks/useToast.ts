/**
 * useToast — global toast bus.
 *
 * The Radix Toast primitives in `components/ui/toast.tsx` mount a single
 * `<ToastProvider>` near the app root. This hook is the only way the rest
 * of the app pushes toasts: it speaks to a Zustand queue that the provider
 * subscribes to.
 */
import { create } from 'zustand';

export type ToastVariant = 'default' | 'success' | 'warning' | 'destructive' | 'info';

export interface ToastInput {
  title?: string;
  description?: string;
  variant?: ToastVariant;
  /** Auto-dismiss after this many ms; 0 = sticky. Default 5000. */
  durationMs?: number;
  /** Optional action button label + handler. */
  action?: { label: string; onClick: () => void };
}

export interface ToastItem extends ToastInput {
  id: string;
  createdAt: number;
}

interface ToastStore {
  toasts: ToastItem[];
  push: (t: ToastInput) => string;
  dismiss: (id: string) => void;
  clear: () => void;
}

const useToastStore = create<ToastStore>((set) => ({
  toasts: [],
  push(input) {
    const id =
      typeof crypto !== 'undefined' && 'randomUUID' in crypto
        ? crypto.randomUUID()
        : `toast_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    const item: ToastItem = {
      id,
      createdAt: Date.now(),
      variant: 'default',
      durationMs: 5000,
      ...input,
    };
    set((s) => ({ toasts: [...s.toasts, item] }));
    return id;
  },
  dismiss(id) {
    set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }));
  },
  clear() {
    set({ toasts: [] });
  },
}));

/** Convenience hook returned to consumers. */
export function useToast() {
  const toasts = useToastStore((s) => s.toasts);
  const push = useToastStore((s) => s.push);
  const dismiss = useToastStore((s) => s.dismiss);
  const clear = useToastStore((s) => s.clear);

  return {
    toasts,
    /** Push a toast and return its id. */
    toast: push,
    success: (description: string, title?: string) =>
      push({ title, description, variant: 'success' }),
    error: (description: string, title?: string) =>
      push({ title: title ?? 'Error', description, variant: 'destructive' }),
    info: (description: string, title?: string) =>
      push({ title, description, variant: 'info' }),
    warn: (description: string, title?: string) =>
      push({ title, description, variant: 'warning' }),
    dismiss,
    clear,
  };
}

/** Internal hook used by `<Toaster>`. */
export function useToastQueue() {
  return useToastStore((s) => ({ toasts: s.toasts, dismiss: s.dismiss }));
}
