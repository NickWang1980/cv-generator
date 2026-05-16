/**
 * CvPreviewModal — preview + regenerate dialog (PRD §F4.3).
 *
 * Left pane:  rendered HTML CV in a contenteditable container so the user
 *             can fix typos inline before exporting.
 * Right pane: "Regenerate with notes" textarea + Print button + Save As
 *             dropdown. While the LLM is streaming, tokens land in the
 *             rendered HTML via a `ws/cv/{generation_id}` channel; if the
 *             WebSocket is unavailable, we fall back to a single REST call.
 */
import * as React from 'react';
import { Loader2, Printer, RefreshCw, Wand2 } from 'lucide-react';

import {
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  Textarea,
} from '@/components/ui';
import { useToast } from '@/hooks/useToast';
import { cv as cvApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { createWebSocket, type WSHandle } from '@/lib/ws';
import type { GeneratedCV } from '@/lib/types';

import SaveAsDropdown from './SaveAsDropdown';

export interface CvPreviewModalProps {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  cv: GeneratedCV | null;
  /** Called after a regeneration succeeds so the parent can refresh queries. */
  onRegenerated?: (next: GeneratedCV) => void;
  className?: string;
}

interface RegenMessage {
  type: 'token' | 'done' | 'error';
  delta?: string;
  message?: string;
  cv_html?: string;
}

export default function CvPreviewModal({
  open,
  onOpenChange,
  cv,
  onRegenerated,
  className,
}: CvPreviewModalProps) {
  const toast = useToast();
  const [notes, setNotes] = React.useState('');
  const [streaming, setStreaming] = React.useState(false);
  const [liveHtml, setLiveHtml] = React.useState<string | null>(null);
  const editableRef = React.useRef<HTMLDivElement | null>(null);
  const wsRef = React.useRef<WSHandle | null>(null);

  React.useEffect(() => {
    if (!open) {
      setNotes('');
      setStreaming(false);
      setLiveHtml(null);
      wsRef.current?.close();
      wsRef.current = null;
    }
  }, [open]);

  const html = liveHtml ?? cv?.cv_html ?? '';

  const handlePrint = () => {
    const node = editableRef.current;
    if (!node) return;
    const win = window.open('', '_blank', 'noopener,width=820,height=1100');
    if (!win) return;
    win.document.write(
      `<!doctype html><html><head><meta charset="utf-8"><title>Print CV</title>` +
        `<style>body{font-family:Inter,system-ui,sans-serif;padding:32px;}</style>` +
        `</head><body>${node.innerHTML}</body></html>`,
    );
    win.document.close();
    win.focus();
    win.print();
  };

  const handleRegenerate = async () => {
    if (!cv) return;
    setStreaming(true);
    setLiveHtml('');

    // Attempt WS streaming; gracefully fall back to REST if WS not available.
    const channel = `cv/${cv.id}`;
    let wsAccumulator = '';
    let wsDone = false;

    const handle = createWebSocket<RegenMessage>(
      channel,
      (msg) => {
        if (msg.type === 'token' && msg.delta) {
          wsAccumulator += msg.delta;
          setLiveHtml(wsAccumulator);
        } else if (msg.type === 'done') {
          wsDone = true;
          if (msg.cv_html) setLiveHtml(msg.cv_html);
        } else if (msg.type === 'error' && msg.message) {
          toast.error(msg.message);
        }
      },
      {
        onStateChange: (state) => {
          // Diagnostic only.
          if (state === 'error') {
            // Surface once.
            console.warn('CV regen WS error');
          }
        },
      },
    );
    wsRef.current = handle;

    // Tell the server to regenerate; the response (or WS done event) is what
    // we wait on.
    try {
      const updated = await cvApi.regenerate(cv.id, {
        profile_id: cv.profile_id,
        ...(notes ? { jd_text: notes } : {}),
      });
      // If the WS never streamed (no `done`/`token`), use the REST payload.
      if (!wsDone && !wsAccumulator) {
        setLiveHtml(updated.cv_html ?? '');
      }
      onRegenerated?.(updated);
      toast.success('CV regenerated');
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Regenerate failed');
    } finally {
      setStreaming(false);
      handle.close();
      wsRef.current = null;
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className={cn('max-w-6xl', className)}>
        <DialogHeader>
          <DialogTitle>CV Preview</DialogTitle>
          <DialogDescription>
            Edit inline on the left. Tweak the prompt on the right and
            regenerate, then export.
          </DialogDescription>
        </DialogHeader>

        {!cv ? (
          <div className="py-10 text-center text-fg-muted text-sm">
            No CV loaded.
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-[1fr_320px] gap-4">
            <div className="min-h-[60vh] rounded-md border border-border bg-surface overflow-auto">
              <div
                ref={editableRef}
                contentEditable
                suppressContentEditableWarning
                className={cn(
                  'p-6 prose prose-sm max-w-none text-fg',
                  'focus:outline-none',
                )}
                dangerouslySetInnerHTML={{ __html: html || '<em>No content.</em>' }}
              />
            </div>

            <aside className="flex flex-col gap-3">
              <div>
                <label
                  htmlFor="regen-notes"
                  className="block text-xs font-semibold uppercase tracking-wide text-fg-muted mb-1"
                >
                  Regenerate with notes
                </label>
                <Textarea
                  id="regen-notes"
                  rows={8}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="e.g. emphasise leadership, shorten the summary…"
                />
              </div>
              <Button
                onClick={handleRegenerate}
                loading={streaming}
                leftIcon={streaming ? <Loader2 className="animate-spin" /> : <Wand2 />}
              >
                Regenerate
              </Button>
              <Button
                variant="secondary"
                leftIcon={<RefreshCw />}
                disabled={streaming}
                onClick={() => setLiveHtml(cv.cv_html ?? '')}
              >
                Reset edits
              </Button>
              <Button
                variant="secondary"
                leftIcon={<Printer />}
                onClick={handlePrint}
              >
                Print
              </Button>
              <SaveAsDropdown cv={cv} />
            </aside>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
