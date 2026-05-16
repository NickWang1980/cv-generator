/**
 * ChangePassword — forced-rotation flow for the bootstrap admin.
 *
 * Two inputs (new + confirm). POSTs /users/me/password via apiClient.
 * Mounted at /settings/password.
 */
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { apiClient } from '@/lib/api';
import { useToast } from '@/hooks/useToast';
import { useAuthStore } from '@/stores/auth';

// Mirror the server-side blocklist so the user sees the rule before submitting.
const FORBIDDEN = new Set(['admin', 'admin123', 'password']);

export default function ChangePassword() {
  const nav = useNavigate();
  const toast = useToast();
  const username = useAuthStore((s) => s.user?.username ?? '');
  const setUser = useAuthStore((s) => s.setUser);
  const [pw, setPw] = useState('');
  const [confirm, setConfirm] = useState('');
  const [submitting, setSubmitting] = useState(false);

  function validate(): string | null {
    if (pw.length < 8) return 'Password must be at least 8 characters.';
    if (pw !== confirm) return 'Passwords do not match.';
    const lower = pw.toLowerCase();
    if (FORBIDDEN.has(lower)) return `"${pw}" is not allowed — pick something else.`;
    if (username && lower === username.toLowerCase())
      return 'Password must not match your username.';
    return null;
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const err = validate();
    if (err) {
      toast.error(err);
      return;
    }
    setSubmitting(true);
    try {
      await apiClient.post('/users/me/password', { new_password: pw });
      // Clear the forced-rotation flag locally so ProtectedRoute lets us
      // navigate away on the next render.
      const u = useAuthStore.getState().user;
      if (u) setUser({ ...u, must_change_password: false } as typeof u);
      toast.success('Password updated.');
      nav('/', { replace: true });
    } catch (e: unknown) {
      // FastAPI ValidationFailedError surfaces as { detail: { message: ... } }
      // — try to extract a useful message before falling back to e.message.
      const anyErr = e as {
        response?: { data?: { detail?: { message?: string } | string } };
        message?: string;
      };
      const detail = anyErr.response?.data?.detail;
      const serverMsg =
        typeof detail === 'string' ? detail : detail?.message;
      toast.error(serverMsg ?? anyErr.message ?? 'Failed to update password');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-bg-subtle px-4">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>Set a new password</CardTitle>
          <p className="text-sm text-fg-muted">
            You must change your password before continuing.
          </p>
        </CardHeader>
        <CardContent>
          <form onSubmit={onSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="new-pw">New password</Label>
              <Input
                id="new-pw"
                type="password"
                autoFocus
                autoComplete="new-password"
                value={pw}
                onChange={(e) => setPw(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="confirm-pw">Confirm password</Label>
              <Input
                id="confirm-pw"
                type="password"
                autoComplete="new-password"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
              />
            </div>
            <ul className="ml-4 list-disc space-y-0.5 text-xs text-fg-muted">
              <li>At least 8 characters</li>
              <li>Cannot be your username</li>
              <li>Cannot be the default <code>admin123</code> or other common values</li>
            </ul>
            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting ? 'Updating…' : 'Update password'}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
