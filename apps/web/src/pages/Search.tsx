/**
 * Matrix Search page — PRD §19.1 hero exact layout.
 *
 * - Eyebrow "MATRIX SEARCH"
 * - Page title (dynamic from query)
 * - Subtitle "Showing X of Y matches across {site names}"
 * - Re-run search primary button
 * - 4 KPI cards (one uses --accent)
 * - FilterChips row
 * - SearchTable card
 * - ProfileGate overlay if no active profile (PRD §F3.1)
 * - SearchProgressDrawer when a run is in-flight (WS subscribed)
 */
import { useMemo, useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Play, RefreshCcw } from 'lucide-react';

import { Button } from '@/components/ui/button';
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import {
  search,
  sites as sitesApi,
  type CreateSearchRunBody,
} from '@/lib/api';
import type { SearchResult, SearchRun, SiteConfig } from '@/lib/types';
import { useProfileStore } from '@/stores/profile';
import { useToast } from '@/hooks/useToast';

import PageHeader from '@/components/layout/PageHeader';
import ProfileGate from '@/components/search/ProfileGate';
import FilterChips from '@/components/search/FilterChips';
import SearchTable from '@/components/search/SearchTable';
import SearchProgressDrawer from '@/components/search/SearchProgressDrawer';

interface Filters {
  minScore?: number;
  starred?: boolean;
  sort?: 'match_score' | 'posted_at' | 'company';
}

export default function Search() {
  const toast = useToast();
  const qc = useQueryClient();
  const activeProfileId = useProfileStore((s) => s.activeProfileId);

  const [keywords, setKeywords] = useState('Senior SRE');
  const [location, setLocation] = useState('Singapore');
  const [runId, setRunId] = useState<string | null>(null);
  const [filters, setFilters] = useState<Filters>({ sort: 'match_score' });
  const [drawerOpen, setDrawerOpen] = useState(false);

  const sitesQ = useQuery({
    queryKey: ['sites'],
    queryFn: () => sitesApi.list(),
  });

  const runQ = useQuery({
    queryKey: ['search', 'run', runId],
    queryFn: () => search.getRun(runId!),
    enabled: !!runId,
    refetchInterval: (q) => {
      const status = (q.state.data as SearchRun | undefined)?.status;
      return status === 'running' || status === 'queued' ? 3_000 : false;
    },
  });

  const resultsQ = useQuery({
    queryKey: ['search', 'results', runId, filters],
    queryFn: () => search.listResults(runId!, filters),
    enabled: !!runId,
  });

  const startMut = useMutation({
    mutationFn: (body: CreateSearchRunBody) => search.createRun(body),
    onSuccess: (run) => {
      setRunId(run.id);
      setDrawerOpen(true);
      qc.invalidateQueries({ queryKey: ['search'] });
      toast.success('Search started');
    },
    onError: (e) =>
      toast.error(e instanceof Error ? e.message : 'Failed to start search'),
  });

  const enabledSites: SiteConfig[] = useMemo(
    () => (sitesQ.data?.items ?? []).filter((s) => s.is_enabled),
    [sitesQ.data],
  );

  const siteCodeToName = useMemo(() => {
    const map = new Map<string, string>();
    for (const s of sitesQ.data?.items ?? []) map.set(s.id, s.display_name);
    return map;
  }, [sitesQ.data]);

  const matches = resultsQ.data?.items ?? [];
  const total = resultsQ.data?.total ?? 0;

  const siteNames = useMemo(() => {
    const set = new Set<string>();
    for (const r of matches) {
      const n = siteCodeToName.get(r.site_config_id);
      if (n) set.add(n);
    }
    return Array.from(set);
  }, [matches, siteCodeToName]);

  const avgScore = useMemo(() => {
    const scored = matches.filter((m: SearchResult) => m.match_score != null);
    if (scored.length === 0) return 0;
    return Math.round(
      (scored.reduce((acc, m) => acc + (m.match_score ?? 0), 0) / scored.length) * 100,
    );
  }, [matches]);

  const elapsedMs = useMemo(() => {
    const run = runQ.data;
    if (!run?.started_at) return 0;
    const end = run.finished_at ? new Date(run.finished_at).getTime() : Date.now();
    return Math.max(0, end - new Date(run.started_at).getTime());
  }, [runQ.data]);

  function submit() {
    if (!activeProfileId) {
      toast.warn('Select a profile first');
      return;
    }
    if (!keywords.trim()) {
      toast.warn('Enter keywords');
      return;
    }
    startMut.mutate({
      profile_id: activeProfileId,
      query: {
        keywords,
        location,
        sites: enabledSites.map((s) => s.id),
      },
    });
  }

  const title = `${keywords || 'New search'}${location ? ` — ${location}` : ''}`;

  if (!activeProfileId) {
    return (
      <div className="relative p-6">
        <ProfileGate />
      </div>
    );
  }

  return (
    <div className="space-y-6 p-6">
      {/* Hero */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <PageHeader eyebrow="MATRIX SEARCH" title={title} />
          <p className="mt-2 text-sm text-fg-muted">
            {runId
              ? `Showing ${matches.length} of ${total} matches across ${
                  siteNames.length > 0 ? siteNames.join(', ') : 'no sites yet'
                }`
              : `Ready to scan ${enabledSites.length} sites`}
          </p>
        </div>
        <Button
          onClick={submit}
          disabled={startMut.isPending}
          leftIcon={runId ? <RefreshCcw className="h-4 w-4" /> : <Play className="h-4 w-4" />}
          aria-label={runId ? 'Re-run search' : 'Run search'}
        >
          {runId ? 'Re-run search' : 'Run search'}
        </Button>
      </div>

      {/* Query controls */}
      <Card>
        <CardContent className="grid gap-3 p-4 sm:grid-cols-2">
          <Input
            placeholder="Keywords (e.g. Senior SRE)"
            value={keywords}
            onChange={(e) => setKeywords(e.target.value)}
            aria-label="Keywords"
          />
          <Input
            placeholder="Location (e.g. Singapore)"
            value={location}
            onChange={(e) => setLocation(e.target.value)}
            aria-label="Location"
          />
        </CardContent>
      </Card>

      {/* KPI row */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi label="Total matches" value={total} />
        <Kpi label="Avg match %" value={`${avgScore}%`} accent />
        <Kpi label="Sites scanned" value={siteNames.length} />
        <Kpi
          label="Time elapsed"
          value={runId ? `${(elapsedMs / 1000).toFixed(1)}s` : '—'}
        />
      </div>

      {/* Filter chips */}
      <FilterChips
        chips={[
          {
            id: 'starred',
            label: 'Starred',
            active: Boolean(filters.starred),
          },
          {
            id: 'high-score',
            label: 'Score ≥ 70%',
            active: (filters.minScore ?? 0) >= 70,
          },
        ]}
        onToggle={(id) => {
          if (id === 'starred')
            setFilters((f) => ({ ...f, starred: !f.starred }));
          if (id === 'high-score')
            setFilters((f) => ({
              ...f,
              minScore: (f.minScore ?? 0) >= 70 ? undefined : 70,
            }));
        }}
      />

      {/* Results table */}
      <Card>
        <CardHeader>
          <CardTitle>Results</CardTitle>
        </CardHeader>
        <CardContent>
          {resultsQ.isLoading && runId ? (
            <Skeleton className="h-64 w-full" />
          ) : runId ? (
            <SearchTable
              results={matches}
              empty={
                <p className="text-fg-muted">
                  No results yet — the worker may still be scraping.
                </p>
              }
            />
          ) : (
            <p className="py-12 text-center text-sm text-fg-muted">
              Configure your query above and click "Run search" to start the matrix scan.
            </p>
          )}
        </CardContent>
      </Card>

      {/* Progress drawer */}
      {runId && (
        <SearchProgressDrawer
          runId={runId}
          open={drawerOpen}
          onClose={() => setDrawerOpen(false)}
        />
      )}
    </div>
  );
}

function Kpi({
  label,
  value,
  accent,
}: {
  label: string;
  value: React.ReactNode;
  accent?: boolean;
}) {
  return (
    <Card>
      <CardContent className="p-4">
        <p className="text-xs font-medium uppercase tracking-wide text-fg-muted">
          {label}
        </p>
        <p
          className={
            accent
              ? 'mt-1 text-2xl font-bold tabular-nums text-accent'
              : 'mt-1 text-2xl font-bold tabular-nums text-fg'
          }
        >
          {value}
        </p>
      </CardContent>
    </Card>
  );
}
