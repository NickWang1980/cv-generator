/**
 * PlanReviewDialog — review the FieldFillPlan returned by the apply worker
 * before the form is submitted (PRD §F5.2).
 *
 * The backend sends a `plan_ready` event over `ws/apply/{job_id}` with an
 * array of rows. Each row has `field_label`, `field_value`, and a
 * `confidence` score (0..1). Rows with confidence < 0.7 are highlighted in
 * `bg-warning-soft` so the user can correct them.
 *
 * On submit, the dialog sends `plan_confirmed` over the same WS handle.
 */
import * as React from 'react';
import { AlertTriangle, Check } from 'lucide-react';

import {
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  Input,
  Table,
  Tbody,
  Td,
  Th,
  Thead,
  Tr,
} from '@/components/ui';
import { cn } from '@/lib/cn';

export interface FieldFillPlanRow {
  field_id?: string;
  field_label: string;
  field_value: string;
  confidence?: number;
  required?: boolean;
  source?: string;
}

export interface PlanReviewDialogProps {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  plan: FieldFillPlanRow[];
  /** Called with the edited plan when the user clicks "Confirm". */
  onConfirm: (plan: FieldFillPlanRow[]) => void;
  className?: string;
}

const LOW_CONFIDENCE_THRESHOLD = 0.7;

export default function PlanReviewDialog({
  open,
  onOpenChange,
  plan,
  onConfirm,
  className,
}: PlanReviewDialogProps) {
  const [rows, setRows] = React.useState<FieldFillPlanRow[]>(plan);

  React.useEffect(() => {
    if (open) setRows(plan);
  }, [open, plan]);

  const update = (idx: number, patch: Partial<FieldFillPlanRow>) => {
    setRows((prev) => {
      const next = prev.slice();
      next[idx] = { ...next[idx], ...patch };
      return next;
    });
  };

  const handleConfirm = () => {
    onConfirm(rows);
    onOpenChange(false);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className={cn('max-w-3xl', className)}>
        <DialogHeader>
          <DialogTitle>Review fill plan</DialogTitle>
          <DialogDescription>
            Confirm or correct the values the worker is about to type into the
            form. Rows highlighted in yellow have low confidence and should be
            reviewed.
          </DialogDescription>
        </DialogHeader>

        <div className="max-h-[60vh] overflow-y-auto">
          <Table>
            <Thead>
              <Tr>
                <Th className="w-1/3">Label</Th>
                <Th>Value</Th>
                <Th className="w-20 text-right">Confidence</Th>
              </Tr>
            </Thead>
            <Tbody>
              {rows.length === 0 ? (
                <Tr>
                  <Td colSpan={3} className="text-center py-6 text-fg-muted text-sm">
                    No fields planned.
                  </Td>
                </Tr>
              ) : (
                rows.map((row, idx) => {
                  const low =
                    typeof row.confidence === 'number' &&
                    row.confidence < LOW_CONFIDENCE_THRESHOLD;
                  return (
                    <Tr
                      key={(row.field_id ?? row.field_label) + idx}
                      className={cn(low && 'bg-warning-soft')}
                    >
                      <Td>
                        <Input
                          value={row.field_label}
                          onChange={(e) =>
                            update(idx, { field_label: e.target.value })
                          }
                          className="h-8 text-xs"
                        />
                        {row.required ? (
                          <span className="text-[10px] text-danger ml-1">
                            required
                          </span>
                        ) : null}
                      </Td>
                      <Td>
                        <Input
                          value={row.field_value}
                          onChange={(e) =>
                            update(idx, { field_value: e.target.value })
                          }
                          className="h-8 text-xs"
                        />
                        {row.source ? (
                          <span className="text-[10px] text-fg-muted">
                            source: {row.source}
                          </span>
                        ) : null}
                      </Td>
                      <Td className="text-right">
                        {typeof row.confidence === 'number' ? (
                          <span
                            className={cn(
                              'inline-flex items-center gap-1 text-xs tabular',
                              low ? 'text-warning' : 'text-success',
                            )}
                          >
                            {low ? (
                              <AlertTriangle className="h-3 w-3" />
                            ) : (
                              <Check className="h-3 w-3" />
                            )}
                            {(row.confidence * 100).toFixed(0)}%
                          </span>
                        ) : (
                          <span className="text-xs text-fg-muted">—</span>
                        )}
                      </Td>
                    </Tr>
                  );
                })
              )}
            </Tbody>
          </Table>
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={handleConfirm} disabled={rows.length === 0}>
            Confirm &amp; submit
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
