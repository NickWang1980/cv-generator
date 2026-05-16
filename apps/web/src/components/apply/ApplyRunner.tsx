/**
 * ApplyRunner — live progress UI for One-Click Apply (PRD §9.3 / §F5).
 *
 * Subscribes to `ws/apply/{job_id}` and renders a step-by-step checklist
 * plus an (optional) live RPA video slot. When the backend sends a
 * `captcha_needed` message, the runner shows a yellow banner and exposes a
 * "Resume" button that posts `captcha_resolved` back over the same socket.
 *
 * Plan-review and field-fill events are bubbled to the parent so the
 * page can decide whether to open `<PlanReviewDialog />`.
 */
import * as React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  Pause,
  Play,
  XCircle,
} from 'lucide-react';

import { Button } from '@/components/ui';
import { cn } from '@/lib/cn';
import { createWebSocket, type WSHandle } from '@/lib/ws';

export type ApplyStepStatus = 'pending' | 'running' | 'done' | 'failed' | 'skipped';

export interface ApplyStep {
  key: string;
  label: string;
  status: ApplyStepStatus;
  message?: string;
}

export interface ApplyRunnerProps {
  jobId: string;
  /** Optional video poster URL while waiting for the live stream. */
  videoPosterUrl?: string;
  /** When the backend sends `plan_ready`, the parent should open the dialog. */
  onPlanReady?: (plan: unknown) => void;
  onFinished?: (status: 'submitted' | 'failed' | 'cancelled') => void;
  className?: string;
}

interface ApplyMessage {
  type:
    | 'step'
    | 'log'
    | 'captcha_needed'
    | 'captcha_resolved'
    | 'plan_ready'
    | 'done'
    | 'error';
  step_key?: string;
  step_label?: string;
  status?: ApplyStepStatus;
  message?: string;
  plan?: unknown;
  result_status?: 'submitted' | 'failed' | 'cancelled';
}

const DEFAULT_STEPS: ApplyStep[] = [
  { key: 'navigate', label: 'URL navigated', status: 'pending' },
  { key: 'map', label: 'Form mapped', status: 'pending' },
  { key: 'fill', label: 'Fields filled', status: 'pending' },
  { key: 'screenshots', label: 'Screenshots captured', status: 'pending' },
  { key: 'submit', label: 'Submitted', status: 'pending' },
];

export default function ApplyRunner({
  jobId,
  videoPosterUrl,
  onPlanReady,
  onFinished,
  className,
}: ApplyRunnerProps) {
  const [steps, setSteps] = React.useState<ApplyStep[]>(DEFAULT_STEPS);
  const [captcha, setCaptcha] = React.useState(false);
  const [log, setLog] = React.useState<string[]>([]);
  const [finalStatus, setFinalStatus] = React.useState<
    'submitted' | 'failed' | 'cancelled' | null
  >(null);
  const wsRef = React.useRef<WSHandle<unknown> | null>(null);

  React.useEffect(() => {
    const h = createWebSocket<ApplyMessage, unknown>(`apply/${jobId}`, (msg) => {
      if (msg.type === 'step' && msg.step_key) {
        setSteps((prev) => {
          const next = prev.slice();
          const idx = next.findIndex((s) => s.key === msg.step_key);
          if (idx >= 0) {
            next[idx] = {
              ...next[idx],
              status: msg.status ?? next[idx].status,
              message: msg.message ?? next[idx].message,
              label: msg.step_label ?? next[idx].label,
            };
          } else {
            next.push({
              key: msg.step_key!,
              label: msg.step_label ?? msg.step_key!,
              status: msg.status ?? 'running',
              message: msg.message,
            });
          }
          return next;
        });
      } else if (msg.type === 'captcha_needed') {
        setCaptcha(true);
      } else if (msg.type === 'captcha_resolved') {
        setCaptcha(false);
      } else if (msg.type === 'plan_ready') {
        onPlanReady?.(msg.plan);
      } else if (msg.type === 'log' && msg.message) {
        setLog((prev) => [...prev.slice(-49), msg.message!]);
      } else if (msg.type === 'done' && msg.result_status) {
        setFinalStatus(msg.result_status);
        onFinished?.(msg.result_status);
      } else if (msg.type === 'error' && msg.message) {
        setLog((prev) => [...prev.slice(-49), `ERROR: ${msg.message}`]);
      }
    });
    wsRef.current = h;
    return () => {
      h.close();
      wsRef.current = null;
    };
  }, [jobId, onPlanReady, onFinished]);

  const resumeCaptcha = () => {
    wsRef.current?.send({ type: 'captcha_resolved' });
    setCaptcha(false);
  };

  return (
    <div className={cn('space-y-4', className)}>
      {captcha ? (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-md border border-warning/40 bg-warning-soft px-3 py-2"
        >
          <div className="flex items-center gap-2 text-warning">
            <Pause className="h-4 w-4" />
            <span className="text-sm font-medium">
              Paused on CAPTCHA. Solve it in the live RPA view and click Resume.
            </span>
          </div>
          <Button
            size="sm"
            variant="secondary"
            leftIcon={<Play className="h-4 w-4" />}
            onClick={resumeCaptcha}
          >
            Resume
          </Button>
        </div>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-[1fr_360px] gap-4">
        <section
          aria-label="Live RPA view"
          className="rounded-md border border-border bg-surface-sunken min-h-[280px] flex items-center justify-center text-fg-muted text-xs"
        >
          {videoPosterUrl ? (
            <img
              src={videoPosterUrl}
              alt="Live RPA preview"
              className="object-cover h-full w-full rounded-md"
            />
          ) : (
            <p>Live RPA preview will appear here when the worker streams.</p>
          )}
        </section>

        <aside className="space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-fg-muted">
            Progress
          </h3>
          <ol className="space-y-2">
            {steps.map((s) => (
              <li
                key={s.key}
                className="flex items-start gap-2 rounded-md border border-border bg-surface px-3 py-2"
              >
                <StepIcon status={s.status} />
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-medium text-fg">{s.label}</div>
                  {s.message ? (
                    <div className="text-xs text-fg-secondary truncate">
                      {s.message}
                    </div>
                  ) : null}
                </div>
              </li>
            ))}
          </ol>

          {finalStatus ? (
            <div
              className={cn(
                'rounded-md px-3 py-2 text-sm font-medium',
                finalStatus === 'submitted'
                  ? 'bg-success-soft text-success'
                  : finalStatus === 'failed'
                    ? 'bg-danger-soft text-danger'
                    : 'bg-bg-subtle text-fg-secondary',
              )}
            >
              Run finished: {finalStatus}
            </div>
          ) : null}

          {log.length > 0 ? (
            <details className="text-xs">
              <summary className="cursor-pointer text-fg-muted">Recent log</summary>
              <pre className="mt-2 bg-bg-subtle rounded p-2 overflow-auto max-h-40">
                {log.join('\n')}
              </pre>
            </details>
          ) : null}
        </aside>
      </div>
    </div>
  );
}

function StepIcon({ status }: { status: ApplyStepStatus }) {
  if (status === 'done') return <CheckCircle2 className="h-4 w-4 text-success mt-0.5" />;
  if (status === 'running')
    return <Loader2 className="h-4 w-4 text-accent animate-spin mt-0.5" />;
  if (status === 'failed') return <XCircle className="h-4 w-4 text-danger mt-0.5" />;
  if (status === 'skipped') return <AlertTriangle className="h-4 w-4 text-warning mt-0.5" />;
  return <Clock className="h-4 w-4 text-fg-muted mt-0.5" />;
}
