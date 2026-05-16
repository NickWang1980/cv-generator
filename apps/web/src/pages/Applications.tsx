/**
 * Applications page — PRD §F6.
 *
 * - List/Kanban toggle in header.
 * - List: filterable table (status, company, date range, source, profile).
 * - Kanban: 8 columns (status values), stacked cards (no drag-drop in v1).
 * - Detail drawer on row click.
 * - Header: New Application + Export CSV.
 */
import { useMemo, useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Plus, Download, LayoutGrid, List as ListIcon, X } from 'lucide-react';

import { Button } from '@/components/ui/button';
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, Thead, Tbody, Tr, Th, Td } from '@/components/ui/table';
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from '@/components/ui/select';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '@/components/ui/dialog';
import { applications } from '@/lib/api';
import type {
  Application,
  ApplicationArtifact,
  ApplicationStatus,
} from '@/lib/types';
import { useToast } from '@/hooks/useToast';

import PageHeader from '@/components/layout/PageHeader';

const STATUSES: ApplicationStatus[] = [
  'draft',
  'submitted',
  'viewed',
  'responded',
  'interview',
  'offer',
  'rejected',
  'withdrawn',
];

const STATUS_LABEL: Record<ApplicationStatus, string> = {
  draft: 'Draft',
  submitted: 'Submitted',
  viewed: 'Viewed',
  responded: 'Responded',
  interview: 'Interview',
  offer: 'Offer',
  rejected: 'Rejected',
  withdrawn: 'Withdrawn',
};

export default function Applications() {
  const toast = useToast();
  const qc = useQueryClient();
  const [view, setView] = useState<'list' | 'kanban'>('list');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [q, setQ] = useState('');
  const [selected, setSelected] = useState<Application | null>(null);
  const [newOpen, setNewOpen] = useState(false);
  const [draft, setDraft] = useState<Partial<Application>>({
    company: '',
    job_title: '',
    status: 'draft',
  });

  const appsQ = useQuery({
    queryKey: ['applications', { statusFilter, q }],
    queryFn: () =>
      applications.list({
        status: statusFilter === 'all' ? undefined : statusFilter,
        q: q || undefined,
        page_size: 200,
      }),
  });

  const items = appsQ.data?.items ?? [];

  const artifactsQ = useQuery({
    queryKey: ['application', selected?.id, 'artifacts'],
    queryFn: () => applications.artifacts(selected!.id),
    enabled: !!selected,
  });

  const createMut = useMutation({
    mutationFn: () => applications.create(draft),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['applications'] });
      setNewOpen(false);
      setDraft({ company: '', job_title: '', status: 'draft' });
      toast.success('Application created');
    },
    onError: (e) =>
      toast.error(e instanceof Error ? e.message : 'Failed to create application'),
  });

  const grouped = useMemo(() => {
    const map = new Map<ApplicationStatus, Application[]>();
    for (const s of STATUSES) map.set(s, []);
    for (const a of items) {
      map.get(a.status)?.push(a);
    }
    return map;
  }, [items]);

  function exportCsv() {
    const headers = [
      'company',
      'job_title',
      'status',
      'source',
      'applied_at',
      'follow_up_at',
      'job_url',
    ];
    const rows = items.map((a) =>
      headers
        .map((h) => {
          const v = (a as unknown as Record<string, unknown>)[h];
          if (v == null) return '';
          const s = String(v).replace(/"/g, '""');
          return /[",\n]/.test(s) ? `"${s}"` : s;
        })
        .join(','),
    );
    const csv = [headers.join(','), ...rows].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `applications-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(url);
    toast.success('CSV exported');
  }

  return (
    <div className="space-y-6 p-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <PageHeader eyebrow="APPLICATIONS" title="Pipeline" />
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-md border border-border bg-surface p-0.5">
            <Button
              variant={view === 'list' ? 'secondary' : 'ghost'}
              size="sm"
              onClick={() => setView('list')}
              aria-label="List view"
            >
              <ListIcon className="h-4 w-4" /> List
            </Button>
            <Button
              variant={view === 'kanban' ? 'secondary' : 'ghost'}
              size="sm"
              onClick={() => setView('kanban')}
              aria-label="Kanban view"
            >
              <LayoutGrid className="h-4 w-4" /> Kanban
            </Button>
          </div>
          <Button variant="secondary" onClick={exportCsv} leftIcon={<Download className="h-4 w-4" />}>
            Export CSV
          </Button>
          <Button onClick={() => setNewOpen(true)} leftIcon={<Plus className="h-4 w-4" />}>
            New Application
          </Button>
        </div>
      </div>

      {/* Filter bar */}
      <Card>
        <CardContent className="grid gap-3 p-4 sm:grid-cols-3">
          <Input
            placeholder="Search company or role"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-label="Search applications"
          />
          <Select value={statusFilter} onValueChange={setStatusFilter}>
            <SelectTrigger aria-label="Status filter">
              <SelectValue placeholder="Status" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All statuses</SelectItem>
              {STATUSES.map((s) => (
                <SelectItem key={s} value={s}>
                  {STATUS_LABEL[s]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <div className="flex items-center text-xs text-fg-muted">
            {appsQ.data ? `${appsQ.data.total} application(s)` : ''}
          </div>
        </CardContent>
      </Card>

      {appsQ.isLoading ? (
        <Skeleton className="h-64 w-full" />
      ) : view === 'list' ? (
        <Card>
          <CardContent className="p-0">
            <Table>
              <Thead>
                <Tr>
                  <Th>Company</Th>
                  <Th>Role</Th>
                  <Th>Status</Th>
                  <Th>Source</Th>
                  <Th>Applied</Th>
                  <Th>Follow-up</Th>
                </Tr>
              </Thead>
              <Tbody>
                {items.length === 0 ? (
                  <Tr>
                    <Td colSpan={6} className="py-12 text-center text-fg-muted">
                      No applications yet.
                    </Td>
                  </Tr>
                ) : (
                  items.map((a) => (
                    <Tr
                      key={a.id}
                      className="cursor-pointer"
                      onClick={() => setSelected(a)}
                    >
                      <Td className="font-medium">{a.company}</Td>
                      <Td>{a.job_title}</Td>
                      <Td>
                        <Badge variant="outline">{STATUS_LABEL[a.status]}</Badge>
                      </Td>
                      <Td className="text-fg-muted">{a.source ?? '—'}</Td>
                      <Td className="tabular-nums">
                        {a.applied_at
                          ? new Date(a.applied_at).toLocaleDateString()
                          : '—'}
                      </Td>
                      <Td className="tabular-nums">
                        {a.follow_up_at
                          ? new Date(a.follow_up_at).toLocaleDateString()
                          : '—'}
                      </Td>
                    </Tr>
                  ))
                )}
              </Tbody>
            </Table>
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-3 overflow-x-auto md:grid-cols-4 xl:grid-cols-8">
          {STATUSES.map((status) => (
            <Card key={status} className="min-w-[220px]">
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center justify-between text-sm">
                  {STATUS_LABEL[status]}
                  <Badge variant="outline">
                    {grouped.get(status)?.length ?? 0}
                  </Badge>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 pb-4">
                {(grouped.get(status) ?? []).map((a) => (
                  <button
                    key={a.id}
                    type="button"
                    onClick={() => setSelected(a)}
                    className="block w-full rounded-md border border-border bg-bg-subtle p-3 text-left hover:border-border-strong"
                  >
                    <p className="truncate text-sm font-medium">{a.company}</p>
                    <p className="truncate text-xs text-fg-muted">{a.job_title}</p>
                  </button>
                ))}
                {(grouped.get(status) ?? []).length === 0 && (
                  <p className="py-2 text-center text-xs text-fg-muted">Empty</p>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Detail drawer (as a side-anchored Dialog) */}
      <Dialog open={!!selected} onOpenChange={(o) => !o && setSelected(null)}>
        <DialogContent className="max-w-2xl">
          {selected && (
            <>
              <DialogHeader>
                <DialogTitle className="flex items-center justify-between">
                  <span>
                    {selected.company} — {selected.job_title}
                  </span>
                  <Badge variant="outline">{STATUS_LABEL[selected.status]}</Badge>
                </DialogTitle>
              </DialogHeader>

              <div className="space-y-4 text-sm">
                <Section title="JD snapshot">
                  <p className="text-fg-muted">
                    {selected.job_url ? (
                      <a
                        className="text-accent hover:underline"
                        href={selected.job_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {selected.job_url}
                      </a>
                    ) : (
                      'No JD link captured.'
                    )}
                  </p>
                </Section>
                <Section title="Notes">
                  <p className="whitespace-pre-wrap text-fg-muted">
                    {selected.notes ?? '—'}
                  </p>
                </Section>
                <Section title="Follow-up reminder">
                  <p className="tabular-nums text-fg-muted">
                    {selected.follow_up_at
                      ? new Date(selected.follow_up_at).toLocaleString()
                      : 'No reminder set.'}
                  </p>
                </Section>
                <Section title="Artifacts">
                  {artifactsQ.isLoading ? (
                    <Skeleton className="h-12 w-full" />
                  ) : (artifactsQ.data ?? []).length === 0 ? (
                    <p className="text-fg-muted">No artifacts yet.</p>
                  ) : (
                    <ul className="space-y-1">
                      {(artifactsQ.data ?? []).map((art: ApplicationArtifact) => (
                        <li key={art.id} className="text-fg-secondary">
                          <Badge variant="secondary" className="mr-2">
                            {art.kind}
                          </Badge>
                          {art.attachment_id}
                        </li>
                      ))}
                    </ul>
                  )}
                </Section>
                <Section title="Timeline">
                  <ol className="space-y-1 text-fg-muted">
                    <li>
                      Created — {new Date(selected.created_at).toLocaleString()}
                    </li>
                    {selected.applied_at && (
                      <li>
                        Applied — {new Date(selected.applied_at).toLocaleString()}
                      </li>
                    )}
                  </ol>
                </Section>
              </div>

              <DialogFooter>
                <Button variant="ghost" onClick={() => setSelected(null)} leftIcon={<X className="h-4 w-4" />}>
                  Close
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* New application dialog */}
      <Dialog open={newOpen} onOpenChange={setNewOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>New application</DialogTitle>
          </DialogHeader>
          <div className="grid gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="new-company">Company</Label>
              <Input
                id="new-company"
                value={draft.company ?? ''}
                onChange={(e) => setDraft({ ...draft, company: e.target.value })}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="new-title">Job title</Label>
              <Input
                id="new-title"
                value={draft.job_title ?? ''}
                onChange={(e) => setDraft({ ...draft, job_title: e.target.value })}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="new-url">Job URL (optional)</Label>
              <Input
                id="new-url"
                value={draft.job_url ?? ''}
                onChange={(e) => setDraft({ ...draft, job_url: e.target.value })}
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setNewOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => createMut.mutate()}
              disabled={
                !draft.company || !draft.job_title || createMut.isPending
              }
            >
              Create
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Section({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-fg-muted">
        {title}
      </h4>
      <div>{children}</div>
    </div>
  );
}
