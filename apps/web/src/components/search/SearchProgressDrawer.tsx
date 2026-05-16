/**
 * SearchProgressDrawer — slide-in panel subscribing to `ws/search/{run_id}`.
 *
 * Renders one chip per site with a running counter (found / scraped / matched)
 * per PRD §9.3. The drawer reuses the radix Dialog primitive in a "side" mode
 * so we don't add another dep.
 */
import * as React from 'react';
import { Activity, X } from 'lucide-react';

import { cn } from '@/lib/cn';
import { createWebSocket, type WSHandle } from '@/lib/ws';

export interface SiteProgress {
  site_code: string;
  display_name?: string;
  status: 'queued' | 'running' | 'succeeded' | 'failed';
  found: number;
  scraped: number;
  matched: number;
}

export interface SearchProgressMessage {
  type: 'site_progress' | 'run_complete' | 'log';
  site_code?: string;
  display_name?: string;
  status?: SiteProgress['status'];
  found?: number;
  scraped?: number;
  matched?: number;
  message?: string;
}

export interface SearchProgressDrawerProps {
  /** The search-run id; null hides the drawer. */
  runId: string | null;
  open: boolean;
  onClose: () => void;
  className?: string;
}

export default function SearchProgressDrawer({
  runId,
  open,
  onClose,
  className,
}: SearchProgressDrawerProps) {
  const [sites, setSites] = React.useState<Map<string, SiteProgress>>(new Map());
  const [logs, setLogs] = React.useState<string[]>([]);
  const handleRef = React.useRef<WSHandle | null>(null);

  React.useEffect(() => {
    if (!runId || !open) return;
    setSites(new Map());
    setLogs([]);
    const h = createWebSocket<SearchProgressMessage>(
      `search/${runId}`,
      (msg) => {
        if (msg.type === 'site_progress' && msg.site_code) {
          setSites((prev) => {
            const next = new Map(prev);
            const cur =
              next.get(msg.site_code!) ??
              ({
                site_code: msg.site_code!,
                display_name: msg.display_name,
                status: 'queued',
                found: 0,
                scraped: 0,
                matched: 0,
              } as SiteProgress);
            next.set(msg.site_code!, {
              ...cur,
              display_name: msg.display_name ?? cur.display_name,
              status: msg.status ?? cur.status,
              found: msg.found ?? cur.found,
              scraped: msg.scraped ?? cur.scraped,
              matched: msg.matched ?? cur.matched,
            });
            return next;
          });
        } else if (msg.type === 'log' && msg.message) {
          setLogs((prev) => [...prev.slice(-99), msg.message!]);
        }
      },
    );
    handleRef.current = h;
    return () => {
      h.close();
      handleRef.current = null;
    };
  }, [runId, open]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-40">
      <div
        aria-hidden
        className="absolute inset-0 bg-[var(--overlay)]"
        onClick={onClose}
      />
      <aside
        role="dialog"
        aria-label="Search progress"
        className={cn(
          'absolute right-0 top-0 h-full w-full max-w-md',
          'bg-surface-raised border-l border-border shadow-lg',
          'flex flex-col',
          className,
        )}
      >
        <header className="flex items-center justify-between border-b border-border px-4 h-12">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-accent" />
            <h2 className="text-sm font-semibold">Search progress</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded p-1 hover:bg-bg-subtle"
          >
            <X className="h-4 w-4" />
          </button>
        </header>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {sites.size === 0 ? (
            <p className="text-sm text-fg-muted">Waiting for site updates…</p>
          ) : (
            <ul className="space-y-2">
              {Array.from(sites.values()).map((s) => (
                <li
                  key={s.site_code}
                  className="rounded-md border border-border bg-surface px-3 py-2"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-medium text-fg">
                      {s.display_name ?? s.site_code}
                    </span>
                    <StatusChip status={s.status} />
                  </div>
                  <div className="mt-1 flex items-center gap-4 text-xs text-fg-secondary tabular">
                    <span>Found {s.found}</span>
                    <span>Scraped {s.scraped}</span>
                    <span>Matched {s.matched}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}

          {logs.length > 0 ? (
            <details className="text-xs">
              <summary className="cursor-pointer text-fg-muted">Recent log</summary>
              <pre className="mt-2 bg-bg-subtle rounded p-2 overflow-auto max-h-40">
                {logs.join('\n')}
              </pre>
            </details>
          ) : null}
        </div>
      </aside>
    </div>
  );
}

function StatusChip({ status }: { status: SiteProgress['status'] }) {
  const map: Record<SiteProgress['status'], string> = {
    queued: 'bg-bg-subtle text-fg-secondary',
    running: 'bg-info-soft text-info',
    succeeded: 'bg-success-soft text-success',
    failed: 'bg-danger-soft text-danger',
  };
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-pill px-2 py-0.5 text-[11px] font-medium',
        map[status],
      )}
    >
      {status}
    </span>
  );
}
