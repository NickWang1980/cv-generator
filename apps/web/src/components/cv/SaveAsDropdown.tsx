/**
 * SaveAsDropdown — "Save As…" menu with PDF / DOCX / HTML / Markdown.
 *
 * Each selection calls the matching API endpoint and triggers a browser
 * download via a temporary anchor. PDF/DOCX come from the API as blobs;
 * HTML/Markdown we synthesise client-side from `GeneratedCV.cv_html` and
 * `cv_json` respectively when the API does not expose dedicated endpoints.
 */
import * as React from 'react';
import { Download, FileText } from 'lucide-react';

import {
  Button,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui';
import { useToast } from '@/hooks/useToast';
import { cv as cvApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import type { GeneratedCV } from '@/lib/types';

export type SaveAsFormat = 'pdf' | 'docx' | 'html' | 'markdown';

export interface SaveAsDropdownProps {
  cv: GeneratedCV;
  className?: string;
}

function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  // Give the browser a moment to start the download before revoking.
  setTimeout(() => URL.revokeObjectURL(url), 1_000);
}

function jsonToMarkdown(cv: GeneratedCV): string {
  // Best-effort fallback: walk top-level keys and emit headed paragraphs.
  if (!cv.cv_json || typeof cv.cv_json !== 'object') {
    return '# Generated CV\n\n(No structured content available.)\n';
  }
  const out: string[] = ['# Generated CV', ''];
  for (const [k, v] of Object.entries(cv.cv_json as Record<string, unknown>)) {
    out.push(`## ${k.replace(/_/g, ' ')}`);
    if (typeof v === 'string' || typeof v === 'number') {
      out.push(String(v));
    } else {
      out.push('```json');
      out.push(JSON.stringify(v, null, 2));
      out.push('```');
    }
    out.push('');
  }
  return out.join('\n');
}

export default function SaveAsDropdown({ cv, className }: SaveAsDropdownProps) {
  const toast = useToast();
  const [busy, setBusy] = React.useState<SaveAsFormat | null>(null);

  const handleSave = async (fmt: SaveAsFormat) => {
    setBusy(fmt);
    try {
      if (fmt === 'pdf') {
        const blob = await cvApi.getPdf(cv.id);
        triggerBlobDownload(blob, `cv-${cv.id}.pdf`);
      } else if (fmt === 'docx') {
        const blob = await cvApi.getDocx(cv.id);
        triggerBlobDownload(blob, `cv-${cv.id}.docx`);
      } else if (fmt === 'html') {
        const html =
          cv.cv_html ??
          `<!doctype html><meta charset="utf-8"><title>CV ${cv.id}</title><pre>${JSON.stringify(cv.cv_json, null, 2)}</pre>`;
        const blob = new Blob([html], { type: 'text/html' });
        triggerBlobDownload(blob, `cv-${cv.id}.html`);
      } else {
        const md = jsonToMarkdown(cv);
        const blob = new Blob([md], { type: 'text/markdown' });
        triggerBlobDownload(blob, `cv-${cv.id}.md`);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to download');
    } finally {
      setBusy(null);
    }
  };

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="secondary"
          leftIcon={<Download />}
          loading={busy !== null}
          className={cn(className)}
        >
          Save As…
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem onSelect={() => handleSave('pdf')}>
          <FileText className="h-4 w-4" /> PDF
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => handleSave('docx')}>
          <FileText className="h-4 w-4" /> DOCX
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => handleSave('html')}>
          <FileText className="h-4 w-4" /> HTML
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => handleSave('markdown')}>
          <FileText className="h-4 w-4" /> Markdown
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
