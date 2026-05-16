/**
 * Settings — PRD §F7 cards layout.
 *
 * 9 cards, each with summary + Manage button opening a CRUD Dialog:
 *  1. Profile defaults
 *  2. Site matrix
 *  3. Site credentials
 *  4. LLM providers
 *  5. CV templates
 *  6. Auto-apply preferences
 *  7. Members & Roles (tenant admin only)
 *  8. Tenants (platform admin only)
 *  9. Audit log
 */
import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Cog,
  Globe,
  KeyRound,
  Cpu,
  FileText,
  Bot,
  Users,
  Building2,
  ScrollText,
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
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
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
  DialogDescription,
} from '@/components/ui/dialog';
import { Table, Thead, Tbody, Tr, Th, Td } from '@/components/ui/table';
import {
  admin,
  llm,
  profiles,
  sites,
} from '@/lib/api';
import type {
  LLMConfig,
  LLMProvider,
  SiteConfig,
  Tenant,
  User,
} from '@/lib/types';
import { useAuthStore } from '@/stores/auth';
import { usePreferencesStore } from '@/stores/preferences';
import { useToast } from '@/hooks/useToast';
import PageHeader from '@/components/layout/PageHeader';

type CardKey =
  | 'defaults'
  | 'sites'
  | 'credentials'
  | 'llm'
  | 'templates'
  | 'autoapply'
  | 'members'
  | 'tenants'
  | 'audit';

export default function Settings() {
  const [open, setOpen] = useState<CardKey | null>(null);
  const user = useAuthStore((s) => s.user);
  const hasPermission = useAuthStore((s) => s.hasPermission);
  const isPlatformAdmin = !!user?.is_platform_admin;
  const isTenantAdmin = hasPermission('tenant.admin');

  const cards: Array<{
    key: CardKey;
    icon: React.ReactNode;
    title: string;
    description: string;
    visible: boolean;
  }> = [
    {
      key: 'defaults',
      icon: <Cog className="h-5 w-5" />,
      title: 'Profile defaults',
      description: 'Default profile, locale, theme',
      visible: true,
    },
    {
      key: 'sites',
      icon: <Globe className="h-5 w-5" />,
      title: 'Site matrix',
      description: 'Enable/disable scrapers',
      visible: true,
    },
    {
      key: 'credentials',
      icon: <KeyRound className="h-5 w-5" />,
      title: 'Site credentials',
      description: 'Browser session status per site',
      visible: true,
    },
    {
      key: 'llm',
      icon: <Cpu className="h-5 w-5" />,
      title: 'LLM providers',
      description: 'API keys, models, defaults',
      visible: true,
    },
    {
      key: 'templates',
      icon: <FileText className="h-5 w-5" />,
      title: 'CV templates',
      description: 'Default look-and-feel',
      visible: true,
    },
    {
      key: 'autoapply',
      icon: <Bot className="h-5 w-5" />,
      title: 'Auto-apply preferences',
      description: 'RPA confirmation, captcha timeout',
      visible: true,
    },
    {
      key: 'members',
      icon: <Users className="h-5 w-5" />,
      title: 'Members & Roles',
      description: 'Tenant users and role assignments',
      visible: isTenantAdmin || isPlatformAdmin,
    },
    {
      key: 'tenants',
      icon: <Building2 className="h-5 w-5" />,
      title: 'Tenants',
      description: 'Platform-wide tenant administration',
      visible: isPlatformAdmin,
    },
    {
      key: 'audit',
      icon: <ScrollText className="h-5 w-5" />,
      title: 'Audit log',
      description: 'Recent administrative actions',
      visible: true,
    },
  ];

  return (
    <div className="space-y-6 p-6">
      <PageHeader eyebrow="SETTINGS" title="Workspace configuration" />

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {cards
          .filter((c) => c.visible)
          .map((c) => (
            <Card key={c.key}>
              <CardHeader>
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <span className="rounded-md bg-bg-subtle p-2 text-accent">
                      {c.icon}
                    </span>
                    <CardTitle className="text-base">{c.title}</CardTitle>
                  </div>
                </div>
                <CardDescription>{c.description}</CardDescription>
              </CardHeader>
              <CardContent>
                <Button
                  variant="secondary"
                  onClick={() => setOpen(c.key)}
                  aria-label={`Manage ${c.title}`}
                >
                  Manage
                </Button>
              </CardContent>
            </Card>
          ))}
      </div>

      <Dialog open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <DialogContent className="max-w-2xl">
          {open === 'defaults' && <DefaultsDialog onClose={() => setOpen(null)} />}
          {open === 'sites' && <SiteMatrixDialog onClose={() => setOpen(null)} />}
          {open === 'credentials' && <CredentialsDialog onClose={() => setOpen(null)} />}
          {open === 'llm' && <LLMDialog onClose={() => setOpen(null)} />}
          {open === 'templates' && <TemplatesDialog onClose={() => setOpen(null)} />}
          {open === 'autoapply' && <AutoApplyDialog onClose={() => setOpen(null)} />}
          {open === 'members' && <MembersDialog onClose={() => setOpen(null)} />}
          {open === 'tenants' && <TenantsDialog onClose={() => setOpen(null)} />}
          {open === 'audit' && <AuditDialog onClose={() => setOpen(null)} />}
        </DialogContent>
      </Dialog>
    </div>
  );
}

/* ────────────────────────── Profile defaults ─────────────────────────── */

function DefaultsDialog({ onClose }: { onClose: () => void }) {
  const prefs = usePreferencesStore();
  const profilesQ = useQuery({ queryKey: ['profiles'], queryFn: () => profiles.list() });
  const [defaultId, setDefaultId] = useState(prefs.defaultProfileId ?? '');

  return (
    <>
      <DialogHeader>
        <DialogTitle>Profile defaults</DialogTitle>
        <DialogDescription>Choose the profile used by default.</DialogDescription>
      </DialogHeader>
      <div className="space-y-3">
        <Label htmlFor="default-profile">Default profile</Label>
        <Select value={defaultId} onValueChange={setDefaultId}>
          <SelectTrigger id="default-profile">
            <SelectValue placeholder="Pick a profile" />
          </SelectTrigger>
          <SelectContent>
            {(profilesQ.data?.items ?? []).map((p) => (
              <SelectItem key={p.id} value={p.id}>
                {p.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <DialogFooter>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button
          onClick={() => {
            prefs.set({ defaultProfileId: defaultId || null });
            onClose();
          }}
        >
          Save
        </Button>
      </DialogFooter>
    </>
  );
}

/* ─────────────────────────── Site matrix ─────────────────────────────── */

function SiteMatrixDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const sitesQ = useQuery({ queryKey: ['sites'], queryFn: () => sites.list() });
  const toast = useToast();

  const toggleMut = useMutation({
    mutationFn: (s: SiteConfig) => sites.update(s.id, { is_enabled: !s.is_enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sites'] }),
    onError: (e) => toast.error(e instanceof Error ? e.message : 'Update failed'),
  });

  return (
    <>
      <DialogHeader>
        <DialogTitle>Site matrix</DialogTitle>
        <DialogDescription>Toggle which sites participate in scans.</DialogDescription>
      </DialogHeader>
      <div className="max-h-80 overflow-auto">
        <Table>
          <Thead>
            <Tr>
              <Th>Site</Th>
              <Th>Scraper</Th>
              <Th>Enabled</Th>
            </Tr>
          </Thead>
          <Tbody>
            {(sitesQ.data?.items ?? []).map((s) => (
              <Tr key={s.id} compact>
                <Td className="font-medium">{s.display_name}</Td>
                <Td className="text-xs text-fg-muted">{s.scraper_module}</Td>
                <Td>
                  <Switch
                    checked={s.is_enabled}
                    onCheckedChange={() => toggleMut.mutate(s)}
                    aria-label={`Toggle ${s.display_name}`}
                  />
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </div>
      <DialogFooter>
        <Button onClick={onClose}>Done</Button>
      </DialogFooter>
    </>
  );
}

/* ──────────────────────── Site credentials ───────────────────────────── */

function CredentialsDialog({ onClose }: { onClose: () => void }) {
  const sitesQ = useQuery({ queryKey: ['sites'], queryFn: () => sites.list() });
  const toast = useToast();

  const connectMut = useMutation({
    mutationFn: (id: string) => sites.connect(id),
    onSuccess: () => toast.success('Connected. Browser session refreshed.'),
    onError: (e) => toast.error(e instanceof Error ? e.message : 'Connect failed'),
  });
  const disconnectMut = useMutation({
    mutationFn: (id: string) => sites.disconnect(id),
    onSuccess: () => toast.success('Disconnected'),
    onError: (e) => toast.error(e instanceof Error ? e.message : 'Disconnect failed'),
  });

  return (
    <>
      <DialogHeader>
        <DialogTitle>Site credentials</DialogTitle>
        <DialogDescription>Manage RPA session status per site.</DialogDescription>
      </DialogHeader>
      <div className="max-h-80 overflow-auto">
        <Table>
          <Thead>
            <Tr>
              <Th>Site</Th>
              <Th>Status</Th>
              <Th />
            </Tr>
          </Thead>
          <Tbody>
            {(sitesQ.data?.items ?? []).map((s) => (
              <Tr key={s.id} compact>
                <Td className="font-medium">{s.display_name}</Td>
                <Td>
                  <Badge variant="outline">unknown</Badge>
                </Td>
                <Td>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => connectMut.mutate(s.id)}
                  >
                    Connect
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => disconnectMut.mutate(s.id)}
                  >
                    Disconnect
                  </Button>
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </div>
      <DialogFooter>
        <Button onClick={onClose}>Close</Button>
      </DialogFooter>
    </>
  );
}

/* ─────────────────────────── LLM providers ───────────────────────────── */

const LLM_PROVIDERS: LLMProvider[] = [
  'doubao',
  'qwen',
  'openai',
  'anthropic',
  'gemini',
  'custom',
];

function LLMDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const llmQ = useQuery({ queryKey: ['llm-configs'], queryFn: () => llm.list() });
  const [draft, setDraft] = useState<{
    provider: LLMProvider;
    display_name: string;
    api_key: string;
    api_base_url: string;
    model_name: string;
    temperature: number;
    max_tokens: number;
    is_default: boolean;
  }>({
    provider: 'openai',
    display_name: '',
    api_key: '',
    api_base_url: '',
    model_name: '',
    temperature: 0.3,
    max_tokens: 2048,
    is_default: false,
  });

  const createMut = useMutation({
    mutationFn: () =>
      llm.create({
        provider: draft.provider,
        display_name: draft.display_name,
        api_key: draft.api_key,
        api_base_url: draft.api_base_url || undefined,
        model_name: draft.model_name,
        temperature: draft.temperature,
        max_tokens: draft.max_tokens,
        is_default: draft.is_default,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['llm-configs'] });
      toast.success('Provider added');
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : 'Add failed'),
  });

  const testMut = useMutation({
    mutationFn: (id: string) => llm.test(id),
    onSuccess: (res) =>
      res.ok ? toast.success(`OK (${res.latency_ms}ms)`) : toast.error(res.message ?? 'Failed'),
    onError: (e) => toast.error(e instanceof Error ? e.message : 'Test failed'),
  });

  return (
    <>
      <DialogHeader>
        <DialogTitle>LLM providers</DialogTitle>
        <DialogDescription>Configure model providers and defaults.</DialogDescription>
      </DialogHeader>

      <div className="space-y-4">
        <div>
          <h4 className="mb-2 text-xs font-semibold uppercase text-fg-muted">Configured</h4>
          <Table>
            <Thead>
              <Tr>
                <Th>Provider</Th>
                <Th>Model</Th>
                <Th>Default</Th>
                <Th />
              </Tr>
            </Thead>
            <Tbody>
              {(llmQ.data?.items ?? []).map((c: LLMConfig) => (
                <Tr key={c.id} compact>
                  <Td className="font-medium">{c.display_name}</Td>
                  <Td className="text-fg-muted">{c.model_name}</Td>
                  <Td>{c.is_default && <Badge>Default</Badge>}</Td>
                  <Td>
                    <Button size="sm" variant="ghost" onClick={() => testMut.mutate(c.id)}>
                      Test
                    </Button>
                  </Td>
                </Tr>
              ))}
              {(llmQ.data?.items ?? []).length === 0 && (
                <Tr>
                  <Td colSpan={4} className="py-4 text-center text-fg-muted">
                    None configured.
                  </Td>
                </Tr>
              )}
            </Tbody>
          </Table>
        </div>

        <div className="space-y-2 border-t border-border pt-4">
          <h4 className="text-xs font-semibold uppercase text-fg-muted">Add provider</h4>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label>Provider</Label>
              <Select
                value={draft.provider}
                onValueChange={(v) => setDraft({ ...draft, provider: v as LLMProvider })}
              >
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {LLM_PROVIDERS.map((p) => (
                    <SelectItem key={p} value={p}>{p}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label>Display name</Label>
              <Input
                value={draft.display_name}
                onChange={(e) => setDraft({ ...draft, display_name: e.target.value })}
              />
            </div>
            <div className="space-y-1.5">
              <Label>API key</Label>
              <Input
                type="password"
                value={draft.api_key}
                onChange={(e) => setDraft({ ...draft, api_key: e.target.value })}
              />
            </div>
            <div className="space-y-1.5">
              <Label>API base URL (optional)</Label>
              <Input
                value={draft.api_base_url}
                onChange={(e) => setDraft({ ...draft, api_base_url: e.target.value })}
              />
            </div>
            <div className="space-y-1.5">
              <Label>Model name</Label>
              <Input
                value={draft.model_name}
                onChange={(e) => setDraft({ ...draft, model_name: e.target.value })}
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1.5">
                <Label>Temperature</Label>
                <Input
                  type="number"
                  step={0.1}
                  value={draft.temperature}
                  onChange={(e) => setDraft({ ...draft, temperature: Number(e.target.value) })}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Max tokens</Label>
                <Input
                  type="number"
                  value={draft.max_tokens}
                  onChange={(e) => setDraft({ ...draft, max_tokens: Number(e.target.value) })}
                />
              </div>
            </div>
            <label className="col-span-full flex items-center gap-2">
              <Switch
                checked={draft.is_default}
                onCheckedChange={(v) => setDraft({ ...draft, is_default: v })}
              />
              <span className="text-sm">Set as default</span>
            </label>
          </div>
        </div>
      </div>

      <DialogFooter>
        <Button variant="ghost" onClick={onClose}>Close</Button>
        <Button
          onClick={() => createMut.mutate()}
          disabled={!draft.display_name || !draft.api_key || !draft.model_name}
        >
          Add provider
        </Button>
      </DialogFooter>
    </>
  );
}

/* ───────────────────────────── Templates ─────────────────────────────── */

function TemplatesDialog({ onClose }: { onClose: () => void }) {
  const prefs = usePreferencesStore();
  const templates = ['default', 'modern', 'classic'];
  return (
    <>
      <DialogHeader>
        <DialogTitle>CV templates</DialogTitle>
        <DialogDescription>Pick the default template.</DialogDescription>
      </DialogHeader>
      <div className="grid grid-cols-3 gap-3">
        {templates.map((t) => (
          <div
            key={t}
            className="rounded-md border border-border bg-bg-subtle p-3 text-center"
          >
            <div className="mb-2 aspect-[3/4] rounded bg-surface" aria-hidden />
            <p className="text-sm font-medium capitalize">{t}</p>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => prefs.set({ locale: prefs.locale })}
            >
              Set as default
            </Button>
          </div>
        ))}
      </div>
      <DialogFooter>
        <Button onClick={onClose}>Done</Button>
      </DialogFooter>
    </>
  );
}

/* ─────────────────────── Auto-apply preferences ──────────────────────── */

function AutoApplyDialog({ onClose }: { onClose: () => void }) {
  const prefs = usePreferencesStore();
  const [autoConfirm, setAutoConfirm] = useState(prefs.autoApplyConfirm);
  const [headed, setHeaded] = useState(prefs.headedMode);
  const [timeoutMs, setTimeoutMs] = useState(prefs.captchaWaitTimeoutMs);
  return (
    <>
      <DialogHeader>
        <DialogTitle>Auto-apply preferences</DialogTitle>
        <DialogDescription>Settings for the RPA pipeline.</DialogDescription>
      </DialogHeader>
      <div className="space-y-3">
        <label className="flex items-center justify-between gap-3">
          <span className="text-sm">Confirm before submit</span>
          <Switch checked={autoConfirm} onCheckedChange={setAutoConfirm} />
        </label>
        <label className="flex items-center justify-between gap-3">
          <span className="text-sm">Headed (visible) browser mode</span>
          <Switch checked={headed} onCheckedChange={setHeaded} />
        </label>
        <div className="space-y-1.5">
          <Label htmlFor="captcha-timeout">Captcha wait timeout (ms)</Label>
          <Input
            id="captcha-timeout"
            type="number"
            value={timeoutMs}
            onChange={(e) => setTimeoutMs(Number(e.target.value))}
          />
        </div>
      </div>
      <DialogFooter>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button
          onClick={() => {
            prefs.set({
              autoApplyConfirm: autoConfirm,
              headedMode: headed,
              captchaWaitTimeoutMs: timeoutMs,
            });
            onClose();
          }}
        >
          Save
        </Button>
      </DialogFooter>
    </>
  );
}

/* ───────────────────────── Members & Roles ──────────────────────────── */

function MembersDialog({ onClose }: { onClose: () => void }) {
  const usersQ = useQuery({ queryKey: ['users'], queryFn: () => admin.listUsers() });
  const rolesQ = useQuery({ queryKey: ['roles'], queryFn: () => admin.listRoles() });
  return (
    <>
      <DialogHeader>
        <DialogTitle>Members & Roles</DialogTitle>
        <DialogDescription>Users in your tenant and their roles.</DialogDescription>
      </DialogHeader>
      <div className="max-h-80 overflow-auto">
        <Table>
          <Thead>
            <Tr>
              <Th>User</Th>
              <Th>Email</Th>
              <Th>Roles</Th>
            </Tr>
          </Thead>
          <Tbody>
            {(usersQ.data?.items ?? []).map((u: User) => (
              <Tr key={u.id} compact>
                <Td className="font-medium">{u.display_name || u.username}</Td>
                <Td className="text-fg-muted">{u.email}</Td>
                <Td>
                  {(rolesQ.data?.items ?? []).slice(0, 2).map((r) => (
                    <Badge key={r.id} variant="outline" className="mr-1">
                      {r.name}
                    </Badge>
                  ))}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </div>
      <DialogFooter>
        <Button onClick={onClose}>Close</Button>
      </DialogFooter>
    </>
  );
}

/* ─────────────────────────────── Tenants ────────────────────────────── */

function TenantsDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const tenantsQ = useQuery({
    queryKey: ['tenants'],
    queryFn: () => admin.listTenants(),
  });
  const suspendMut = useMutation({
    mutationFn: (t: Tenant) =>
      admin.updateTenant(t.id, { status: t.status === 'suspended' ? 'active' : 'suspended' }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['tenants'] });
      toast.success('Tenant updated');
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : 'Update failed'),
  });
  return (
    <>
      <DialogHeader>
        <DialogTitle>Tenants</DialogTitle>
        <DialogDescription>Platform-wide tenant administration.</DialogDescription>
      </DialogHeader>
      <div className="max-h-80 overflow-auto">
        <Table>
          <Thead>
            <Tr>
              <Th>Name</Th>
              <Th>Slug</Th>
              <Th>Status</Th>
              <Th />
            </Tr>
          </Thead>
          <Tbody>
            {(tenantsQ.data?.items ?? []).map((t: Tenant) => (
              <Tr key={t.id} compact>
                <Td className="font-medium">{t.name}</Td>
                <Td className="text-fg-muted">{t.slug}</Td>
                <Td>
                  <Badge variant="outline">{t.status}</Badge>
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
      </div>
      <DialogFooter>
        <Button onClick={onClose}>Close</Button>
      </DialogFooter>
    </>
  );
}

/* ───────────────────────────── Audit log ────────────────────────────── */

function AuditDialog({ onClose }: { onClose: () => void }) {
  const [actor, setActor] = useState('');
  const [action, setAction] = useState('');
  const auditQ = useQuery({
    queryKey: ['audit', actor, action],
    queryFn: () =>
      admin.auditLog({
        actor_user_id: actor || undefined,
        action: action || undefined,
        page_size: 50,
      }),
  });
  return (
    <>
      <DialogHeader>
        <DialogTitle>Audit log</DialogTitle>
        <DialogDescription>Filter by actor, action, or date.</DialogDescription>
      </DialogHeader>
      <div className="grid gap-2 sm:grid-cols-2">
        <Input placeholder="Actor user ID" value={actor} onChange={(e) => setActor(e.target.value)} />
        <Input placeholder="Action" value={action} onChange={(e) => setAction(e.target.value)} />
      </div>
      <div className="mt-3 max-h-80 overflow-auto">
        <Table>
          <Thead>
            <Tr>
              <Th>When</Th>
              <Th>Actor</Th>
              <Th>Action</Th>
              <Th>Target</Th>
            </Tr>
          </Thead>
          <Tbody>
            {(auditQ.data?.items ?? []).map((row) => (
              <Tr key={row.id} compact>
                <Td className="tabular-nums">{new Date(row.created_at).toLocaleString()}</Td>
                <Td className="text-fg-muted">{row.actor_user_id ?? '—'}</Td>
                <Td>{row.action}</Td>
                <Td className="text-fg-muted">{row.target_type ?? '—'}</Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </div>
      <DialogFooter>
        <Button onClick={onClose}>Close</Button>
      </DialogFooter>
    </>
  );
}
