/**
 * ProfileGate — forces the user to pick or create a profile before entering
 * Search / CV Studio (PRD §F3.1).
 *
 * Renders a Dialog (non-dismissible) listing the user's profiles. Selecting
 * one calls `useProfileStore.setActive(...)`. A "Create profile" button
 * navigates to /profiles/new (the page is owned by another agent).
 */
import * as React from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Loader2, Plus } from 'lucide-react';

import {
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui';
import { profiles as profilesApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { useProfileStore } from '@/stores/profile';

export interface ProfileGateProps {
  /** Force-open even when an active profile exists (e.g. "switch profile"). */
  open?: boolean;
  onClose?: () => void;
  className?: string;
}

export default function ProfileGate({ open, onClose, className }: ProfileGateProps) {
  const navigate = useNavigate();
  const activeProfileId = useProfileStore((s) => s.activeProfileId);
  const setActive = useProfileStore((s) => s.setActive);

  const shouldShow = open ?? !activeProfileId;
  const [internalOpen, setInternalOpen] = React.useState(shouldShow);

  React.useEffect(() => setInternalOpen(shouldShow), [shouldShow]);

  const { data, isLoading } = useQuery({
    queryKey: ['profiles', 'list'],
    queryFn: () => profilesApi.list({ page: 1, page_size: 50 }),
    enabled: internalOpen,
  });

  const handlePick = (id: string) => {
    setActive(id);
    setInternalOpen(false);
    onClose?.();
  };

  return (
    <Dialog
      open={internalOpen}
      onOpenChange={(v) => {
        // Block dismissal unless a profile is already active.
        if (!v && activeProfileId) {
          setInternalOpen(false);
          onClose?.();
        }
      }}
    >
      <DialogContent
        showClose={Boolean(activeProfileId)}
        className={cn('max-w-lg', className)}
      >
        <DialogHeader>
          <DialogTitle>Pick an active profile</DialogTitle>
          <DialogDescription>
            Search and CV generation are scoped to a single profile so the
            results match the experience you want to highlight.
          </DialogDescription>
        </DialogHeader>

        <div className="max-h-72 overflow-y-auto -mx-2">
          {isLoading ? (
            <div className="flex items-center justify-center py-10 text-fg-muted text-sm">
              <Loader2 className="h-4 w-4 animate-spin mr-2" /> Loading profiles…
            </div>
          ) : (data?.items ?? []).length === 0 ? (
            <p className="px-2 py-4 text-sm text-fg-muted">
              No profiles yet. Create your first profile to continue.
            </p>
          ) : (
            <ul className="px-2 space-y-1">
              {(data?.items ?? []).map((p) => (
                <li key={p.id}>
                  <button
                    type="button"
                    onClick={() => handlePick(p.id)}
                    className={cn(
                      'w-full text-left rounded-md border px-3 py-2',
                      'transition-colors duration-fast ease-standard',
                      'hover:bg-bg-subtle hover:border-border-strong',
                      activeProfileId === p.id
                        ? 'border-accent bg-accent-soft text-accent-soft-fg'
                        : 'border-border bg-surface text-fg',
                    )}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-medium truncate">{p.label}</div>
                        <div className="text-xs text-fg-secondary truncate">
                          {p.headline ?? p.current_position ?? '—'}
                        </div>
                      </div>
                      {p.is_default ? (
                        <span className="text-[11px] font-medium rounded-pill bg-info-soft text-info px-2 py-0.5">
                          Default
                        </span>
                      ) : null}
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <DialogFooter>
          <Button
            variant="secondary"
            leftIcon={<Plus />}
            onClick={() => {
              setInternalOpen(false);
              navigate('/profiles/new');
            }}
          >
            Create profile
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
