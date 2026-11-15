import React, { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useNavigate, useLocation } from 'react-router-dom';
import { ShieldCheck, Snowflake, ArrowRight, Clock } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { Button, Input, ErrorAlert } from '../../components/common';

const loginSchema = z.object({
  organization_code: z
    .string()
    .min(1, 'Organization code is required')
    .max(50, 'Organization code must be at most 50 characters')
    .trim(),
  email: z.string().min(1, 'Email is required').email('Invalid email address').trim().toLowerCase(),
  password: z.string().min(1, 'Password is required').max(128, 'Password too long'),
});

type LoginFormData = z.infer<typeof loginSchema>;

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [authError, setAuthError] = useState<string | null>(null);

  const searchParams = new URLSearchParams(location.search);
  const isSessionExpired = searchParams.get('session_expired') === 'true';

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormData>({
    resolver: zodResolver(loginSchema),
    defaultValues: {
      organization_code: '',
      email: '',
      password: '',
    },
  });

  const onSubmit = async (data: LoginFormData) => {
    setAuthError(null);
    try {
      const user = await login(data);
      // Route based on role or intended destination
      const fromPath = (location.state as { from?: { pathname?: string } })?.from?.pathname;
      if (user.role === 'CUSTOMER') {
        navigate(fromPath && fromPath.startsWith('/portal') ? fromPath : '/portal', { replace: true });
      } else {
        navigate(fromPath && !fromPath.startsWith('/portal') ? fromPath : '/dashboard', { replace: true });
      }
    } catch (err: unknown) {
      if (err instanceof Error) {
        setAuthError(err.message);
      } else {
        setAuthError('Authentication failed. Please verify your credentials.');
      }
    }
  };

  return (
    <div className="min-h-screen bg-slate-900 flex flex-col justify-center py-12 sm:px-6 lg:px-8 relative overflow-hidden">
      {/* Background ambient accents */}
      <div className="absolute top-0 -left-1/4 w-1/2 h-1/2 bg-emerald-500/10 rounded-full blur-3xl pointer-events-none" />
      <div className="absolute bottom-0 -right-1/4 w-1/2 h-1/2 bg-indigo-500/10 rounded-full blur-3xl pointer-events-none" />

      <div className="sm:mx-auto sm:w-full sm:max-w-md z-10 px-4">
        {/* Brand Header */}
        <div className="text-center">
          <div className="inline-flex items-center justify-center p-3 rounded-2xl bg-slate-800 border border-slate-700/60 shadow-xl mb-4">
            <Snowflake className="h-8 w-8 text-emerald-400" />
          </div>
          <h2 className="text-2xl font-bold tracking-tight text-white">ColdChain360</h2>
          <p className="mt-1 text-xs text-slate-400">Enterprise Cold Storage & Logistics Management</p>
        </div>

        {/* Login Card */}
        <div className="mt-8 bg-white rounded-2xl shadow-2xl p-6 sm:p-8 border border-slate-100">
          <div className="mb-6">
            <h3 className="text-base font-semibold text-slate-900">Sign in to your account</h3>
            <p className="mt-1 text-xs text-slate-500">
              Enter your tenant organization code and credentials to access the facility system.
            </p>
          </div>

          {authError && (
            <div className="mb-5">
              <ErrorAlert
                title="Authentication failed"
                message={authError}
              />
            </div>
          )}

          {isSessionExpired && !authError && (
            <div className="mb-5 p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs flex items-start gap-2.5">
              <Clock className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
              <div>
                <span className="font-semibold">Session expired:</span> Your session ended due to 15 minutes of inactivity. Please sign in again.
              </div>
            </div>
          )}

          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
            <div>
              <Input
                label="Organization Code"
                placeholder="e.g. ORG001"
                required
                autoComplete="organization"
                error={errors.organization_code?.message}
                {...register('organization_code')}
              />
            </div>

            <div>
              <Input
                label="Email Address"
                type="email"
                placeholder="operator@coldchain.com"
                required
                autoComplete="email"
                error={errors.email?.message}
                {...register('email')}
              />
            </div>

            <div>
              <Input
                label="Password"
                type="password"
                placeholder="••••••••••••"
                required
                autoComplete="current-password"
                error={errors.password?.message}
                {...register('password')}
              />
            </div>

            <div className="pt-2">
              <Button
                type="submit"
                variant="primary"
                size="md"
                isLoading={isSubmitting}
                rightIcon={<ArrowRight className="h-4 w-4" />}
                className="w-full bg-slate-900 hover:bg-slate-800 text-white font-medium py-2.5"
              >
                Sign In
              </Button>
            </div>
          </form>

          {/* Security footnote */}
          <div className="mt-6 pt-5 border-t border-slate-100 flex items-center justify-center gap-1.5 text-[11px] text-slate-400">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
            <span>Encrypted tenant session with rotating HttpOnly credentials</span>
          </div>
        </div>
      </div>
    </div>
  );
};

