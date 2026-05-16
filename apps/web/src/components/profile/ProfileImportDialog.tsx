/**
 * ProfileImportDialog — drives the parse-and-merge import flow (PRD §F1.3).
 *
 * Steps:
 *   1. User picks a source (file / LinkedIn URL / Credly username) — the
 *      `mode` prop picks which input to show.
 *   2. Submitting POSTs to /profiles/import/* and receives an ImportJob id.
 *   3. We poll GET /import-jobs/:id every 2 s until status is succeeded /
 *      failed / partial, showing a progress bar.
 *   4. On success, we render a "Review & Merge" panel that diffs the parsed
 *      `result_json` against the live profile (simple side-by-side cards).
 */
import * as React from 'react';
import { Loader2, UploadCloud } from 'lucide-react';

import {
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  Input,
  Label,
} from '@/components/ui';
import { useToast } from '@/hooks/useToast';
import { profiles as profilesApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import type { ImportJob } from '@/lib/types';

export interface ProfileImportDialogProps {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  mode: 'file' | 'linkedin' | 'credly';
  targetProfileId: string;
  /** Called with the import-job id after the user confirms the merge. */
  onImported?: (importJobId: string) => void;
}

export default function ProfileImportDialog({
  open,
  onOpenChange,
  mode,
  targetProfileId,
  onImported,
}: ProfileImportDialogProps) {
  const toast = useToast();
  const [file, setFile] = React.useState<File | null>(null);
  const [url, setUrl] = React.useState('');
  const [credlyUser, setCredlyUser] = React.useState('');
  const [submitting, setSubmitting] = React.useState(false);
  const [job, setJob] = React.useState<ImportJob | null>(null);

  React.useEffect(() => {
    if (!open) {
      // Reset on close
      setFile(null);
      setUrl('');
      setCredlyUser('');
      setSubmitting(false);
      setJob(null);
    }
  }, [open]);

  // Poll job status every 2 s while running.
  React.useEffect(() => {
    if (!job || job.status === 'succeeded' || job.status === 'failed' || job.status === 'partial') {
      return;
    }
    const id = window.setInterval(async () => {
      try {
        const updated = await profilesApi.getImportJob(job.id);
        setJob(updated);
      } catch (err) {
        toast.error(
          err instanceof Error ? err.message : 'Failed to fetch import-job status',
        );
        window.clearInterval(id);
      }
    }, 2_000);
    return () => window.clearInterval(id);
  }, [job, toast]);

  const handleSubmit = async () => {
    setSubmitting(true);
    try {
      let created: ImportJob;
      if (mode === 'file') {
        if (!file) {
          toast.error('Pick a file first');
          return;
        }
        created = await profilesApi.importFile(file);
      } else if (mode === 'linkedin') {
        if (!url) {
          toast.error('Enter a LinkedIn URL');
          return;
        }
        created = await profilesApi.importLinkedIn({ url });
      } else {
        created = await profilesApi.importCredly(
          credlyUser ? { username: credlyUser } : undefined,
        );
      }
      setJob(created);
      toast.info('Import started — parsing in the background…');
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to start import');
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmMerge = () => {
    if (!job) return;
    onImported?.(job.id);
    onOpenChange(false);
  };

  const title =
    mode === 'file'
      ? 'Import from file'
      : mode === 'linkedin'
        ? 'Import from LinkedIn URL'
        : 'Import from Credly';

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            Parsed results will be merged into profile{' '}
            <code className="font-mono text-xs">{targetProfileId.slice(0, 8)}</code>.
            You can review and approve the changes before they are written.
          </DialogDescription>
        </DialogHeader>

        {/* Step 1 — Input */}
        {!job ? (
          <div className="space-y-4">
            {mode === 'file' ? (
              <div className="space-y-2">
                <Label htmlFor="import-file">Source file (PDF, DOCX, image)</Label>
                <div className="flex items-center gap-3">
                  <Input
                    id="import-file"
                    type="file"
                    accept=".pdf,.docx,.png,.jpg,.jpeg"
                    onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                  />
                  <UploadCloud className="h-5 w-5 text-fg-muted" />
                </div>
                {file ? (
                  <p className="text-xs text-fg-muted">
                    {file.name} ({Math.round(file.size / 1024)} KB)
                  </p>
                ) : null}
              </div>
            ) : mode === 'linkedin' ? (
              <div className="space-y-2">
                <Label htmlFor="import-url">LinkedIn profile URL</Label>
                <Input
                  id="import-url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  placeholder="https://www.linkedin.com/in/your-handle"
                />
              </div>
            ) : (
              <div className="space-y-2">
                <Label htmlFor="import-credly">Credly username (optional)</Label>
                <Input
                  id="import-credly"
                  value={credlyUser}
                  onChange={(e) => setCredlyUser(e.target.value)}
                  placeholder="Leave blank to use connected account"
                />
              </div>
            )}
          </div>
        ) : (
          // Step 2/3 — Progress + Review
          <div className="space-y-4">
            <ProgressBar value={job.progress ?? 0} status={job.status} />
            {job.error_message ? (
              <p className="text-sm text-danger">{job.error_message}</p>
            ) : null}
            {(job.status === 'succeeded' || job.status === 'partial') && (
              <ReviewMerge result={job.result_json} />
            )}
          </div>
        )}

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          {!job ? (
            <Button onClick={handleSubmit} loading={submitting}>
              Start import
            </Button>
          ) : job.status === 'succeeded' || job.status === 'partial' ? (
            <Button onClick={handleConfirmMerge}>Apply merge</Button>
          ) : (
            <Button disabled>
              <Loader2 className="h-4 w-4 animate-spin" /> Parsing…
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ProgressBar({
  value,
  status,
}: {
  value: number;
  status: ImportJob['status'];
}) {
  const pct = Math.max(0, Math.min(100, value));
  const color =
    status === 'failed'
      ? 'bg-danger'
      : status === 'succeeded'
        ? 'bg-success'
        : status === 'partial'
          ? 'bg-warning'
          : 'bg-accent';
  return (
    <div>
      <div className="flex items-center justify-between text-xs mb-1">
        <span className="text-fg-secondary">Status: {status}</span>
        <span className="font-medium tabular">{pct}%</span>
      </div>
      <div className="h-2 w-full rounded-full bg-bg-subtle overflow-hidden">
        <div
          className={cn('h-full transition-all duration-base', color)}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

function ReviewMerge({ result }: { result: unknown }) {
  // For v1 we render a side-by-side card with the parsed JSON. The Profiles
  // page can replace this slot with a richer diff view if it wants to.
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Existing profile</CardTitle>
        </CardHeader>
        <CardContent className="text-xs text-fg-secondary">
          Current values will be merged with the parsed fields when you apply.
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Parsed result</CardTitle>
        </CardHeader>
        <CardContent>
          <pre className="text-[11px] leading-snug overflow-auto max-h-72 bg-bg-subtle rounded p-2">
            {JSON.stringify(result ?? {}, null, 2)}
          </pre>
        </CardContent>
      </Card>
    </div>
  );
}
