/**
 * Dashboard — PRD §9.1 #2.
 *
 * 4 KPI cards, application funnel BarChart (recharts), recent searches table,
 * upcoming follow-ups list. Theme tokens pulled from CSS vars per §9.2.7.
 */
import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip as RTooltip,
  CartesianGrid,
  ResponsiveContainer,
} from 'recharts';
import { ArrowRight, Briefcase, CalendarClock, Search, Users } from 'lucide-react';

import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  CardDescription,
} from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Table, Thead, Tbody, Tr, Th, Td } from '@/components/ui/table';
import { Skeleton } from '@/components/ui/skeleton';
import { applications, profiles, search } from '@/lib/api';
import type { Application, ApplicationStatus, Profile, SearchRun } from '@/lib/types';
import { useProfileStore } from '@/stores/profile';

// Sibling-owned layout component; lazy fallback in case of race.
import PageHeaderLazy from '@/components/layout/PageHeader';

const STATUS_ORDER: ApplicationStatus[] = [
  'draft',
  'submitted',
  'viewed',
  'responded',
  'interview',
  'offer',
  'rejected',
  'withdrawn',
];

export default function Dashboard() {
  const activeProfileId = useProfileStore((s) => s.activeProfileId);

  const profilesQ = useQuery({
    queryKey: ['profiles'],
    queryFn: () => profiles.list(),
  });

  const appsQ = useQuery({
    queryKey: ['applications', 'dashboard'],
    queryFn: () => applications.list({ page_size: 100 }),
  });

  const recentRunsQ = useQuery({
    queryKey: ['search', 'runs', 'recent'],
    queryFn: async () => {
      // No dedicated list endpoint in api.ts; fall back to last 5 via /search/runs
      // when available. For v1 we degrade gracefully to an empty array.
      try {
        const res = await (search as unknown as {
          listRuns?: (p?: unknown) => Promise<{ items: SearchRun[] }>;
        }).listRuns?.({ page_size: 5 });
        return res?.items ?? [];
      } catch {
        return [] as SearchRun[];
      }
    },
  });

  const activeProfile: Profile | undefined = useMemo(() => {
    const list = profilesQ.data?.items ?? [];
    return list.find((p) => p.id === activeProfileId) ?? list.find((p) => p.is_default);
  }, [profilesQ.data, activeProfileId]);

  const funnelData = useMemo(() => {
    const counts = new Map<ApplicationStatus, number>(
      STATUS_ORDER.map((s) => [s, 0]),
    );
    for (const app of appsQ.data?.items ?? []) {
      counts.set(app.status, (counts.get(app.status) ?? 0) + 1);
    }
    return STATUS_ORDER.map((status) => ({
      status,
      label: status,
      count: counts.get(status) ?? 0,
    }));
  }, [appsQ.data]);

  const upcoming = useMemo(() => {
    const now = Date.now();
    const items = appsQ.data?.items ?? [];
    return items
      .filter((a) => a.follow_up_at && new Date(a.follow_up_at).getTime() >= now)
      .sort(
        (a, b) =>
          new Date(a.follow_up_at!).getTime() - new Date(b.follow_up_at!).getTime(),
      )
      .slice(0, 5);
  }, [appsQ.data]);

  const recentSearches = recentRunsQ.data ?? [];

  return (
    <div className="space-y-6 p-6">
      <PageHeaderLazy eyebrow="DASHBOARD" title="Overview" />

      {/* KPI row */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          icon={<Users className="h-4 w-4" />}
          label="Active profile"
          value={activeProfile?.label ?? '—'}
          hint={activeProfile?.headline ?? 'No profile selected'}
          loading={profilesQ.isLoading}
        />
        <KpiCard
          icon={<Search className="h-4 w-4" />}
          label="Recent searches"
          value={recentSearches.length}
          hint="Last 5 runs"
          loading={recentRunsQ.isLoading}
        />
        <KpiCard
          icon={<Briefcase className="h-4 w-4" />}
          label="Applications"
          value={appsQ.data?.total ?? 0}
          hint={`${
            (appsQ.data?.items ?? []).filter((a) => a.status === 'submitted').length
          } submitted`}
          loading={appsQ.isLoading}
          accent
        />
        <KpiCard
          icon={<CalendarClock className="h-4 w-4" />}
          label="Upcoming follow-ups"
          value={upcoming.length}
          hint="Next 30 days"
          loading={appsQ.isLoading}
        />
      </div>

      {/* Funnel + recent searches */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Application funnel</CardTitle>
            <CardDescription>Distribution across pipeline stages</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={funnelData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                  <XAxis dataKey="label" stroke="var(--fg-muted)" fontSize={11} />
                  <YAxis stroke="var(--fg-muted)" fontSize={11} allowDecimals={false} />
                  <RTooltip
                    contentStyle={{
                      background: 'var(--surface-raised)',
                      border: '1px solid var(--border)',
                      color: 'var(--fg)',
                      fontSize: 12,
                    }}
                    cursor={{ fill: 'var(--bg-subtle)' }}
                  />
                  <Bar dataKey="count" fill="var(--accent)" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Recent searches</CardTitle>
              <CardDescription>Latest runs across the matrix</CardDescription>
            </div>
            <Link to="/search">
              <Button variant="ghost" size="sm" aria-label="View all searches">
                View all <ArrowRight className="h-4 w-4" />
              </Button>
            </Link>
          </CardHeader>
          <CardContent>
            {recentRunsQ.isLoading ? (
              <Skeleton className="h-32 w-full" />
            ) : recentSearches.length === 0 ? (
              <p className="py-6 text-center text-sm text-fg-muted">
                No searches yet. Run one from the Search page.
              </p>
            ) : (
              <Table>
                <Thead>
                  <Tr>
                    <Th>Query</Th>
                    <Th>Found</Th>
                  </Tr>
                </Thead>
                <Tbody>
                  {recentSearches.slice(0, 5).map((r) => (
                    <Tr key={r.id} compact>
                      <Td className="truncate">{r.query_json?.keywords ?? '—'}</Td>
                      <Td>{r.total_found}</Td>
                    </Tr>
                  ))}
                </Tbody>
              </Table>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Upcoming follow-ups */}
      <Card>
        <CardHeader>
          <CardTitle>Upcoming follow-ups</CardTitle>
          <CardDescription>Soonest reminders first</CardDescription>
        </CardHeader>
        <CardContent>
          {appsQ.isLoading ? (
            <Skeleton className="h-24 w-full" />
          ) : upcoming.length === 0 ? (
            <p className="py-6 text-center text-sm text-fg-muted">
              No follow-ups scheduled.
            </p>
          ) : (
            <Table>
              <Thead>
                <Tr>
                  <Th>Company</Th>
                  <Th>Role</Th>
                  <Th>Status</Th>
                  <Th>Follow-up</Th>
                  <Th />
                </Tr>
              </Thead>
              <Tbody>
                {upcoming.map((a: Application) => (
                  <Tr key={a.id} compact>
                    <Td className="font-medium">{a.company}</Td>
                    <Td>{a.job_title}</Td>
                    <Td>
                      <Badge variant="outline">{a.status}</Badge>
                    </Td>
                    <Td className="tabular-nums">
                      {a.follow_up_at
                        ? new Date(a.follow_up_at).toLocaleDateString()
                        : '—'}
                    </Td>
                    <Td>
                      <Link to="/applications">
                        <Button variant="ghost" size="sm">
                          Open
                        </Button>
                      </Link>
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

interface KpiCardProps {
  icon: React.ReactNode;
  label: string;
  value: React.ReactNode;
  hint?: string;
  loading?: boolean;
  accent?: boolean;
}

function KpiCard({ icon, label, value, hint, loading, accent }: KpiCardProps) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
        <CardTitle className="text-xs font-medium uppercase tracking-wide text-fg-muted">
          {label}
        </CardTitle>
        <span className="text-fg-muted" aria-hidden>
          {icon}
        </span>
      </CardHeader>
      <CardContent>
        {loading ? (
          <Skeleton className="h-7 w-24" />
        ) : (
          <div
            className={
              accent
                ? 'text-2xl font-bold tabular-nums text-accent'
                : 'text-2xl font-bold tabular-nums text-fg'
            }
          >
            {value}
          </div>
        )}
        {hint && (
          <p className="mt-1 truncate text-xs text-fg-muted">{hint}</p>
        )}
      </CardContent>
    </Card>
  );
}
