/**
 * Profiles page — PRD §9.1 #3.
 *
 * Left: list of profiles (Card grid).
 * Right: ProfileEditor for the selected profile, or empty state.
 * Header: Import dropdown + New Profile button.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  FileText,
  Linkedin,
  Award,
  Image as ImageIcon,
  Link as LinkIcon,
  Plus,
  MoreHorizontal,
  Copy,
  Trash2,
} from 'lucide-react';

import { Button } from '@/components/ui/button';
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
} from '@/components/ui/dropdown-menu';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { profiles } from '@/lib/api';
import { getAccessToken } from '@/lib/auth';
import type { ImportJob, Profile } from '@/lib/types';
import { useProfileStore } from '@/stores/profile';
import { useToast } from '@/hooks/useToast';

import PageHeader from '@/components/layout/PageHeader';
import ProfileEditor from '@/components/profile/ProfileEditor';

export default function Profiles() {
  const qc = useQueryClient();
  const toast = useToast();
  const activeId = useProfileStore((s) => s.activeProfileId);
  const setActive = useProfileStore((s) => s.setActive);
  const [linkedinOpen, setLinkedinOpen] = useState(false);
  const [linkedinUrl, setLinkedinUrl] = useState('');
  const [importJob, setImportJob] = useState<ImportJob | null>(null);
  const [importLog, setImportLog] = useState<
    Array<{ ts: string; event: string; raw: Record<string, unknown> }>
  >([]);
  const pollRef = useRef<number | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const logEndRef = useRef<HTMLDivElement | null>(null);

  const profilesQ = useQuery({
    queryKey: ['profiles'],
    queryFn: () => profiles.list(),
  });

  const items = profilesQ.data?.items ?? [];

  const selected = useMemo<Profile | undefined>(
    () => items.find((p) => p.id === activeId) ?? items[0],
    [items, activeId],
  );

  // Auto-select first profile on first load
  useEffect(() => {
    if (!activeId && items.length > 0) {
      setActive(items[0].id);
    }
  }, [activeId, items, setActive]);

  const createMut = useMutation({
    mutationFn: () => profiles.create({ label: 'Untitled profile' }),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ['profiles'] });
      setActive(p.id);
      toast.success('Profile created');
    },
    onError: (e) =>
      toast.error(e instanceof Error ? e.message : 'Failed to create profile'),
  });

  const updateMut = useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: Partial<Profile> }) =>
      profiles.update(id, patch),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['profiles'] });
      toast.success('Profile saved');
    },
    onError: (e) =>
      toast.error(e instanceof Error ? e.message : 'Failed to save profile'),
  });

  const duplicateMut = useMutation({
    mutationFn: (id: string) => profiles.duplicate(id),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ['profiles'] });
      setActive(p.id);
      toast.success('Profile duplicated');
    },
    onError: (e) =>
      toast.error(e instanceof Error ? e.message : 'Duplicate failed'),
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => profiles.remove(id),
    onSuccess: (_, deletedId) => {
      qc.invalidateQueries({ queryKey: ['profiles'] });
      if (activeId === deletedId) setActive('');
      toast.success('Profile deleted');
    },
    onError: (e) =>
      toast.error(e instanceof Error ? e.message : 'Delete failed'),
  });

  // Poll an active ImportJob (DB-backed status/progress) and stream rich
  // events via WebSocket (worker publishes to import:{id}).
  useEffect(() => {
    if (!importJob) return;
    const terminal: ImportJob['status'][] = ['succeeded', 'failed', 'partial'];
    const isTerminal = terminal.includes(importJob.status);

    if (isTerminal) {
      if (importJob.status === 'succeeded' || importJob.status === 'partial') {
        qc.invalidateQueries({ queryKey: ['profiles'] });
      }
      // Keep the WS open briefly so a trailing 'finished' event isn't lost.
      return;
    }

    // DB polling (fallback / authoritative status)
    pollRef.current = window.setInterval(async () => {
      try {
        const next = await profiles.getImportJob(importJob.id);
        setImportJob(next);
      } catch (e) {
        toast.error(
          e instanceof Error ? e.message : 'Failed to fetch import status',
        );
      }
    }, 2000);

    // Open WebSocket once per job
    if (!wsRef.current && importJob.id) {
      const token = getAccessToken();
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      // Vite proxies /ws/* to the FastAPI backend (see vite.config.ts).
      const url = `${proto}//${window.location.host}/ws/import/${encodeURIComponent(
        importJob.id,
      )}?token=${encodeURIComponent(token ?? '')}`;
      const ws = new WebSocket(url);
      wsRef.current = ws;

      const append = (event: string, raw: Record<string, unknown>) => {
        setImportLog((prev) => {
          const next = [
            ...prev,
            { ts: new Date().toLocaleTimeString(), event, raw },
          ];
          // Cap at 200 lines so the dialog doesn't explode.
          return next.length > 200 ? next.slice(next.length - 200) : next;
        });
      };

      ws.addEventListener('open', () => append('ws.open', { url }));
      ws.addEventListener('message', (msg) => {
        try {
          const payload = JSON.parse(msg.data);
          const ev = typeof payload.event === 'string' ? payload.event : 'message';
          append(ev, payload);
        } catch {
          append('message', { raw: String(msg.data) });
        }
      });
      ws.addEventListener('error', () => append('ws.error', {}));
      ws.addEventListener('close', () => append('ws.close', {}));
    }

    return () => {
      if (pollRef.current !== null) {
        window.clearInterval(pollRef.current);
        pollRef.current = null;
      }
    };
  }, [importJob, qc, toast]);

  // Reset log + close WS when the dialog closes.
  useEffect(() => {
    if (importJob === null) {
      if (wsRef.current) {
        try {
          wsRef.current.close();
        } catch {
          /* ignore */
        }
        wsRef.current = null;
      }
      setImportLog([]);
    }
  }, [importJob]);

  // Autoscroll the log to the bottom on new entries.
  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [importLog]);

  // POST /profiles/import/* returns { import_job_id, status } (not a full
  // ImportJob row). Hydrate the full row so downstream code sees `.id`.
  async function hydrateImportJob(
    created: { import_job_id?: string; id?: string },
  ): Promise<ImportJob> {
    const id = created.import_job_id ?? created.id;
    if (!id) throw new Error('API returned no import job id');
    return await profiles.getImportJob(id);
  }

  const importFileMut = useMutation({
    mutationFn: async (file: File) => {
      const created = (await profiles.importFile(file)) as unknown as {
        import_job_id?: string;
        id?: string;
      };
      return hydrateImportJob(created);
    },
    onSuccess: (job) => {
      setImportJob(job);
      toast.info('Import started');
    },
    onError: (e) =>
      toast.error(e instanceof Error ? e.message : 'Import failed'),
  });

  const importLinkedinMut = useMutation({
    mutationFn: async (url: string) => {
      const created = (await profiles.importLinkedIn({ url })) as unknown as {
        import_job_id?: string;
        id?: string;
      };
      return hydrateImportJob(created);
    },
    onSuccess: (job) => {
      setLinkedinOpen(false);
      setLinkedinUrl('');
      setImportJob(job);
      toast.info(
        'LinkedIn import started — a sign-in window will open if no cookies are stored yet.',
      );
    },
    onError: (e) =>
      toast.error(e instanceof Error ? e.message : 'LinkedIn import failed'),
  });

  const importCredlyMut = useMutation({
    mutationFn: async () => {
      const created = (await profiles.importCredly({})) as unknown as {
        import_job_id?: string;
        id?: string;
      };
      return hydrateImportJob(created);
    },
    onSuccess: (job) => {
      setImportJob(job);
      toast.info('Credly import started');
    },
    onError: (e) =>
      toast.error(e instanceof Error ? e.message : 'Credly import failed'),
  });

  function pickFile(accept: string) {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = accept;
    input.onchange = () => {
      const f = input.files?.[0];
      if (f) importFileMut.mutate(f);
    };
    input.click();
  }

  return (
    <div className="space-y-6 p-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <PageHeader eyebrow="PROFILES" title="Identity matrix" />
        <div className="flex items-center gap-2">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="secondary">Import</Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onSelect={() => pickFile('.pdf,application/pdf')}>
                <FileText className="mr-2 h-4 w-4" /> PDF
              </DropdownMenuItem>
              <DropdownMenuItem
                onSelect={() =>
                  pickFile(
                    '.docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                  )
                }
              >
                <FileText className="mr-2 h-4 w-4" /> DOCX
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => pickFile('image/*')}>
                <ImageIcon className="mr-2 h-4 w-4" /> Image (OCR)
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem onSelect={() => setLinkedinOpen(true)}>
                <Linkedin className="mr-2 h-4 w-4" /> LinkedIn URL
              </DropdownMenuItem>
              <DropdownMenuItem
                onSelect={() => importCredlyMut.mutate()}
                disabled={importCredlyMut.isPending}
              >
                <Award className="mr-2 h-4 w-4" /> Credly
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <Button
            onClick={() => createMut.mutate()}
            disabled={createMut.isPending}
            leftIcon={<Plus className="h-4 w-4" />}
          >
            New Profile
          </Button>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        {/* Left: profile list */}
        <div className="space-y-3">
          {profilesQ.isLoading ? (
            <>
              <Skeleton className="h-24 w-full" />
              <Skeleton className="h-24 w-full" />
            </>
          ) : items.length === 0 ? (
            <Card>
              <CardContent className="py-8 text-center text-sm text-fg-muted">
                No profiles yet. Click "New Profile" to start.
              </CardContent>
            </Card>
          ) : (
            items.map((p) => (
              <div
                key={p.id}
                role="button"
                tabIndex={0}
                onClick={() => setActive(p.id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') setActive(p.id);
                }}
                aria-label={`Select profile ${p.label}`}
                className="block w-full cursor-pointer text-left"
              >
                <Card
                  className={
                    selected?.id === p.id
                      ? 'ring-2 ring-accent transition'
                      : 'transition hover:border-border-strong'
                  }
                >
                  <CardHeader className="pb-2">
                    <CardTitle className="flex items-center justify-between gap-2 text-base">
                      <span className="truncate">{p.label}</span>
                      <div className="flex shrink-0 items-center gap-1">
                        {p.is_default && <Badge variant="default">Default</Badge>}
                        <DropdownMenu>
                          <DropdownMenuTrigger asChild>
                            <Button
                              variant="ghost"
                              size="icon"
                              aria-label={`Actions for ${p.label}`}
                              onClick={(e) => e.stopPropagation()}
                            >
                              <MoreHorizontal className="h-4 w-4" />
                            </Button>
                          </DropdownMenuTrigger>
                          <DropdownMenuContent
                            align="end"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <DropdownMenuItem
                              onSelect={() => duplicateMut.mutate(p.id)}
                              disabled={duplicateMut.isPending}
                            >
                              <Copy className="mr-2 h-4 w-4" /> Duplicate
                            </DropdownMenuItem>
                            <DropdownMenuSeparator />
                            <DropdownMenuItem
                              onSelect={() => {
                                if (
                                  window.confirm(
                                    `Delete profile "${p.label}"? This is a soft-delete; it can be restored from the admin audit log.`,
                                  )
                                )
                                  deleteMut.mutate(p.id);
                              }}
                              disabled={deleteMut.isPending}
                              className="text-danger focus:text-danger"
                            >
                              <Trash2 className="mr-2 h-4 w-4" /> Delete
                            </DropdownMenuItem>
                          </DropdownMenuContent>
                        </DropdownMenu>
                      </div>
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="pb-4">
                    <CardDescription className="line-clamp-2">
                      {p.headline ?? p.current_position ?? 'No headline yet'}
                    </CardDescription>
                  </CardContent>
                </Card>
              </div>
            ))
          )}
        </div>

        {/* Right: editor or empty state */}
        <div>
          {selected ? (
            <ProfileEditor
              profile={selected}
              sections={{
                experiences: selected.experiences,
                educations: selected.educations,
                skills: selected.skills,
                languages: selected.languages,
                projects: selected.projects,
                certificates: selected.certificates,
                publications: selected.publications,
                awards: selected.awards,
                volunteer: selected.volunteer,
                recommendations: selected.recommendations,
                social: selected.social_links,
              }}
              saving={updateMut.isPending}
              onSave={async (patch) => {
                await updateMut.mutateAsync({ id: selected.id, patch });
              }}
              onImported={() => qc.invalidateQueries({ queryKey: ['profiles'] })}
            />
          ) : (
            <Card>
              <CardContent className="flex h-64 items-center justify-center text-fg-muted">
                Select a profile on the left to view or edit.
              </CardContent>
            </Card>
          )}
        </div>
      </div>

      {/* Import-progress dialog (file + linkedin + credly all funnel through here) */}
      <Dialog
        open={!!importJob}
        onOpenChange={(open) => {
          if (!open) setImportJob(null);
        }}
      >
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>
              {importJob?.source === 'linkedin_url'
                ? 'Importing from LinkedIn'
                : 'Importing profile'}
            </DialogTitle>
          </DialogHeader>
          {importJob && (
            <div className="space-y-3 text-sm">
              <div className="flex items-center justify-between">
                <span className="text-fg-secondary">Status</span>
                <span className="font-medium">
                  {importJob.status}
                  {importJob.progress != null
                    ? ` · ${importJob.progress}%`
                    : null}
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-bg-subtle">
                <div
                  className={
                    importJob.status === 'failed'
                      ? 'h-full bg-danger transition-all'
                      : importJob.status === 'succeeded'
                        ? 'h-full bg-success transition-all'
                        : 'h-full bg-accent transition-all'
                  }
                  style={{ width: `${Math.max(5, importJob.progress ?? 0)}%` }}
                />
              </div>
              {importJob.source === 'linkedin_url' &&
                importJob.status === 'running' && (
                  <p className="text-xs text-fg-muted">
                    A Chromium window will pop up if no LinkedIn cookies are
                    stored yet. Complete the sign-in there — including any
                    2FA / email verification — and this dialog will continue
                    automatically.
                  </p>
                )}
              {importJob.error_message && (
                <p className="text-xs text-danger">{importJob.error_message}</p>
              )}
              {importJob.status === 'succeeded' && (
                <p className="text-xs text-success">
                  Profile updated. You can close this dialog.
                </p>
              )}

              {/* Live event log streamed from /ws/import/{job_id} */}
              <div>
                <div className="mb-1 flex items-center justify-between text-xs">
                  <span className="text-fg-muted">
                    Worker log ({importLog.length})
                  </span>
                  {importLog.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setImportLog([])}
                      className="text-xs text-fg-muted underline-offset-2 hover:text-fg hover:underline"
                    >
                      Clear
                    </button>
                  )}
                </div>
                <div
                  className="h-64 overflow-auto rounded border border-border bg-bg-subtle p-2 font-mono text-[11px] leading-relaxed"
                  aria-label="Import event log"
                >
                  {importLog.length === 0 ? (
                    <p className="text-fg-muted">
                      Waiting for worker events…
                    </p>
                  ) : (
                    importLog.map((entry, i) => (
                      <div key={i} className="whitespace-pre-wrap break-all">
                        <span className="text-fg-muted">[{entry.ts}]</span>{' '}
                        <span className="font-medium">{entry.event}</span>
                        {Object.keys(entry.raw).length > 0 && (
                          <span className="text-fg-secondary">
                            {' '}
                            {JSON.stringify(
                              Object.fromEntries(
                                Object.entries(entry.raw).filter(
                                  ([k]) =>
                                    k !== 'event' && k !== 'import_job_id',
                                ),
                              ),
                            )}
                          </span>
                        )}
                      </div>
                    ))
                  )}
                  <div ref={logEndRef} />
                </div>
              </div>
            </div>
          )}
          <DialogFooter>
            <Button variant="ghost" onClick={() => setImportJob(null)}>
              Close
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* LinkedIn URL dialog */}
      <Dialog open={linkedinOpen} onOpenChange={setLinkedinOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Import from LinkedIn URL</DialogTitle>
          </DialogHeader>
          <div className="space-y-3">
            <Label htmlFor="linkedin-url">Public LinkedIn profile URL</Label>
            <Input
              id="linkedin-url"
              placeholder="https://www.linkedin.com/in/your-handle/"
              leftIcon={<LinkIcon className="h-4 w-4" />}
              value={linkedinUrl}
              onChange={(e) => setLinkedinUrl(e.target.value)}
            />
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setLinkedinOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => importLinkedinMut.mutate(linkedinUrl)}
              disabled={!linkedinUrl || importLinkedinMut.isPending}
            >
              Import
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
