/**
 * Admin — combined platform-admin landing page.
 *
 * Tabs: Tenants, Users, Roles, Audit. Full-page tabular layouts that mirror
 * the Settings dialogs but with more breathing room and bulk actions.
 */
import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';

import {
  Tabs,
  TabsList,
  TabsTrigger,
  TabsContent,
} from '@/components/ui/tabs';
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
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '@/components/ui/dialog';
import { admin } from '@/lib/api';
import type { Role, Tenant, User } from '@/lib/types';
import { useToast } from '@/hooks/useToast';
import { useAuthStore } from '@/stores/auth';
import PageHeader from '@/components/layout/PageHeader';

export default function Admin() {
  const user = useAuthStore((s) => s.user);
  if (!user?.is_platform_admin) {
    return (
      <div className="p-6">
        <PageHeader eyebrow="ADMIN" title="Access denied" />
        <p className="mt-4 text-sm text-fg-muted">
          You need the platform-admin role to view this page.
        </p>
      </div>
    );
  }
  return (
    <div className="space-y-6 p-6">
      <PageHeader eyebrow="ADMIN" title="Platform administration" />
      <Tabs defaultValue="tenants">
        <TabsList>
          <TabsTrigger value="tenants">Tenants</TabsTrigger>
          <TabsTrigger value="users">Users</TabsTrigger>
          <TabsTrigger value="roles">Roles</TabsTrigger>
          <TabsTrigger value="audit">Audit</TabsTrigger>
        </TabsList>
        <TabsContent value="tenants">
          <TenantsTab />
        </TabsContent>
        <TabsContent value="users">
          <UsersTab />
        </TabsContent>
        <TabsContent value="roles">
          <RolesTab />
        </TabsContent>
        <TabsContent value="audit">
          <AuditTab />
        </TabsContent>
      </Tabs>
    </div>
  );
}

/* ────────────────────────────── Tenants ─────────────────────────────── */

function TenantsTab() {
  const qc = useQueryClient();
  const toast = useToast();
  const tenantsQ = useQuery({
    queryKey: ['tenants'],
    queryFn: () => admin.listTenants(),
  });
  const [createOpen, setCreateOpen] = useState(false);
  const [draft, setDraft] = useState({ name: '', slug: '' });

  const createMut = useMutation({
    mutationFn: () => admin.createTenant(draft),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['tenants'] });
      setCreateOpen(false);
      setDraft({ name: '', slug: '' });
      toast.success('Tenant created');
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : 'Create failed'),
  });

  const suspendMut = useMutation({
    mutationFn: (t: Tenant) =>
      admin.updateTenant(t.id, {
        status: t.status === 'suspended' ? 'active' : 'suspended',
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['tenants'] }),
    onError: (e) => toast.error(e instanceof Error ? e.message : 'Update failed'),
  });

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0">
        <CardTitle>Tenants</CardTitle>
        <Button onClick={() => setCreateOpen(true)}>New tenant</Button>
      </CardHeader>
      <CardContent>
        {tenantsQ.isLoading ? (
          <Skeleton className="h-32 w-full" />
        ) : (
          <Table>
            <Thead>
              <Tr>
                <Th>Name</Th>
                <Th>Slug</Th>
                <Th>Status</Th>
                <Th>Created</Th>
                <Th />
              </Tr>
            </Thead>
            <Tbody>
              {(tenantsQ.data?.items ?? []).map((t: Tenant) => (
                <Tr key={t.id}>
                  <Td className="font-medium">{t.name}</Td>
                  <Td className="text-fg-muted">{t.slug}</Td>
                  <Td>
                    <Badge variant="outline">{t.status}</Badge>
                  </Td>
                  <Td className="tabular-nums">
                    {new Date(t.created_at).toLocaleDateString()}
                  </Td>
                  <Td>
                    <Button size="sm" variant="ghost" onClick={() => suspendMut.mutate(t)}>
                      {t.status === 'suspended' ? 'Resume' : 'Suspend'}
                    </Button>
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
      </CardContent>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>New tenant</DialogTitle>
          </DialogHeader>
          <div className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor="tenant-name">Name</Label>
              <Input
                id="tenant-name"
                value={draft.name}
                onChange={(e) => setDraft({ ...draft, name: e.target.value })}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="tenant-slug">Slug</Label>
              <Input
                id="tenant-slug"
                value={draft.slug}
                onChange={(e) => setDraft({ ...draft, slug: e.target.value })}
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setCreateOpen(false)}>Cancel</Button>
            <Button onClick={() => createMut.mutate()} disabled={!draft.name || !draft.slug}>
              Create
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}

/* ─────────────────────────────── Users ──────────────────────────────── */

function UsersTab() {
  const qc = useQueryClient();
  const toast = useToast();
  const [q, setQ] = useState('');
  const usersQ = useQuery({
    queryKey: ['users', q],
    queryFn: () => admin.listUsers({ q: q || undefined }),
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => admin.deleteUser(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['users'] });
      toast.success('User deleted');
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : 'Delete failed'),
  });

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0">
        <CardTitle>Users</CardTitle>
        <Input
          className="max-w-xs"
          placeholder="Search users…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label="Search users"
        />
      </CardHeader>
      <CardContent>
        {usersQ.isLoading ? (
          <Skeleton className="h-32 w-full" />
        ) : (
          <Table>
            <Thead>
              <Tr>
                <Th>Username</Th>
                <Th>Email</Th>
                <Th>Platform admin</Th>
                <Th>Last login</Th>
                <Th />
              </Tr>
            </Thead>
            <Tbody>
              {(usersQ.data?.items ?? []).map((u: User) => (
                <Tr key={u.id}>
                  <Td className="font-medium">{u.username}</Td>
                  <Td className="text-fg-muted">{u.email}</Td>
                  <Td>{u.is_platform_admin ? <Badge>Admin</Badge> : '—'}</Td>
                  <Td className="tabular-nums">
                    {u.last_login_at
                      ? new Date(u.last_login_at).toLocaleDateString()
                      : '—'}
                  </Td>
                  <Td>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => deleteMut.mutate(u.id)}
                      aria-label={`Delete ${u.username}`}
                    >
                      Delete
                    </Button>
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

/* ─────────────────────────────── Roles ──────────────────────────────── */

function RolesTab() {
  const rolesQ = useQuery({ queryKey: ['roles'], queryFn: () => admin.listRoles() });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Roles</CardTitle>
      </CardHeader>
      <CardContent>
        {rolesQ.isLoading ? (
          <Skeleton className="h-32 w-full" />
        ) : (
          <Table>
            <Thead>
              <Tr>
                <Th>Name</Th>
                <Th>Description</Th>
                <Th>Scope</Th>
              </Tr>
            </Thead>
            <Tbody>
              {(rolesQ.data?.items ?? []).map((r: Role) => (
                <Tr key={r.id}>
                  <Td className="font-medium">{r.name}</Td>
                  <Td className="text-fg-muted">{r.description ?? '—'}</Td>
                  <Td>{r.is_system ? <Badge variant="secondary">System</Badge> : 'Tenant'}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

/* ─────────────────────────────── Audit ──────────────────────────────── */

function AuditTab() {
  const [actor, setActor] = useState('');
  const [action, setAction] = useState('');
  const auditQ = useQuery({
    queryKey: ['audit', actor, action],
    queryFn: () =>
      admin.auditLog({
        actor_user_id: actor || undefined,
        action: action || undefined,
        page_size: 100,
      }),
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Audit log</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="mb-3 grid gap-2 sm:grid-cols-3">
          <Input placeholder="Actor user ID" value={actor} onChange={(e) => setActor(e.target.value)} />
          <Input placeholder="Action" value={action} onChange={(e) => setAction(e.target.value)} />
        </div>
        {auditQ.isLoading ? (
          <Skeleton className="h-32 w-full" />
        ) : (
          <Table>
            <Thead>
              <Tr>
                <Th>When</Th>
                <Th>Actor</Th>
                <Th>Action</Th>
                <Th>Target</Th>
                <Th>IP</Th>
              </Tr>
            </Thead>
            <Tbody>
              {(auditQ.data?.items ?? []).map((row) => (
                <Tr key={row.id} compact>
                  <Td className="tabular-nums">{new Date(row.created_at).toLocaleString()}</Td>
                  <Td className="text-fg-muted">{row.actor_user_id ?? '—'}</Td>
                  <Td>{row.action}</Td>
                  <Td className="text-fg-muted">{row.target_type ?? '—'}</Td>
                  <Td className="text-fg-muted">{row.ip_address ?? '—'}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}
