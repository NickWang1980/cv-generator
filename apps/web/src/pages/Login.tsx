/**
 * Login page — PRD §19.1 styling.
 *
 * Centered card on bg-bg-subtle with "OPENJOBSPREDATOR" wordmark above.
 * Username/Password form using react-hook-form + zod. On success:
 *  - store tokens via lib/auth.setTokens
 *  - hydrate useAuthStore via me.get()
 *  - redirect to / (or to /settings/password if must_change_password)
 */
import { useForm } from 'react-hook-form';
import { z } from 'zod';
import { useNavigate, useSearchParams, Link } from 'react-router-dom';
import { useState } from 'react';
import { Loader2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Checkbox } from '@/components/ui/checkbox';
import { auth as authApi, me as meApi } from '@/lib/api';
import { setTokens } from '@/lib/auth';
import { useAuthStore } from '@/stores/auth';
import { useToast } from '@/hooks/useToast';

const loginSchema = z.object({
  username: z.string().min(1, 'Username is required'),
  password: z.string().min(1, 'Password is required'),
  remember: z.boolean().optional(),
});

type LoginFormValues = z.infer<typeof loginSchema>;

interface LoginResponseExtras {
  must_change_password?: boolean;
}

export default function Login() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { error: toastError } = useToast();
  const [submitting, setSubmitting] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginFormValues>({
    defaultValues: { username: '', password: '', remember: true },
  });

  async function onSubmit(values: LoginFormValues) {
    const parsed = loginSchema.safeParse(values);
    if (!parsed.success) {
      toastError(parsed.error.errors[0]?.message ?? 'Invalid input');
      return;
    }
    setSubmitting(true);
    try {
      const tokens = (await authApi.login({
        username: values.username,
        password: values.password,
      })) as Awaited<ReturnType<typeof authApi.login>> & LoginResponseExtras;
      setTokens(tokens.access_token, tokens.refresh_token);

      const profile = await meApi.get();
      const setUser = useAuthStore.getState().setUser;
      setUser(profile.user);
      useAuthStore.setState({
        user: profile.user,
        tenant: profile.tenant,
        roles: profile.roles,
        permissions: profile.permissions,
        accessToken: tokens.access_token,
        refreshToken: tokens.refresh_token,
      });

      if (tokens.must_change_password) {
        navigate('/settings/password', { replace: true });
        return;
      }
      const next = params.get('next') || '/';
      navigate(next, { replace: true });
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : 'Login failed. Check credentials.';
      toastError(msg);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-bg-subtle px-4">
      <div className="mb-8 text-center">
        <h1
          className="text-3xl font-bold tracking-[0.18em] text-fg"
          aria-label="Career Predator"
        >
          Career Predator
        </h1>
        <p className="mt-2 text-xs uppercase tracking-widest text-fg-muted">
          AI-driven job predator
        </p>
      </div>

      <Card className="w-full max-w-sm">
        <CardContent className="p-6">
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
            <div className="space-y-1.5">
              <Label htmlFor="username">Username</Label>
              <Input
                id="username"
                autoComplete="username"
                autoFocus
                {...register('username')}
                aria-invalid={!!errors.username}
              />
              {errors.username && (
                <p className="text-xs text-danger">{errors.username.message}</p>
              )}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="password">Password</Label>
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                {...register('password')}
                aria-invalid={!!errors.password}
              />
              {errors.password && (
                <p className="text-xs text-danger">{errors.password.message}</p>
              )}
            </div>

            <div className="flex items-center justify-between text-sm">
              <label className="flex cursor-pointer items-center gap-2">
                <Checkbox id="remember" {...register('remember')} />
                <span className="text-fg-secondary">Remember me</span>
              </label>
              <Link
                to="/forgot-password"
                className="text-accent hover:underline"
                tabIndex={-1}
              >
                Forgot password?
              </Link>
            </div>

            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" /> Signing in…
                </>
              ) : (
                'Sign in'
              )}
            </Button>
          </form>
        </CardContent>
      </Card>

      <p className="mt-6 text-xs text-fg-muted">
        v1.0 - Single tenant - Self-hosted
      </p>
    </div>
  );
}
