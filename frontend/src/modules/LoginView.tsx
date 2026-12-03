import { useState, type FormEvent } from 'react';
import { ArrowRight, Eye, EyeOff, Lock, Mail, Moon, ShieldCheck, Sun, UserCheck } from 'lucide-react';
import { loginUser } from '../api';
import { AmbientGlow } from '../components/AmbientGlow';
import type { AuthUser, ThemeMode } from '../types';

export function LoginView({
  theme,
  onToggleTheme,
  onAuthenticated,
}: {
  theme: ThemeMode;
  onToggleTheme: () => void;
  onAuthenticated: (user: AuthUser, remember: boolean) => void;
}) {
  const [email, setEmail] = useState('analyst@stockwise.demo');
  const [password, setPassword] = useState('StockWise2025!');
  const [showPassword, setShowPassword] = useState(false);
  const [remember, setRemember] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const performLogin = async (loginEmail: string, loginPassword: string) => {
    setError(null);
    setSubmitting(true);
    try {
      const user = await loginUser(loginEmail, loginPassword);
      onAuthenticated(user, remember);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in. Please check credentials.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!email.trim() || !password) {
      setError('Please enter both your workspace email and password.');
      return;
    }
    void performLogin(email, password);
  };

  const quickLogin = (presetEmail: string) => {
    setEmail(presetEmail);
    setPassword('StockWise2025!');
    void performLogin(presetEmail, 'StockWise2025!');
  };

  return (
    <>
      <AmbientGlow />
      <div className="sw-shell min-h-screen flex flex-col justify-between px-4 py-6 sm:px-6">
        {/* Top Utility Row */}
        <div className="max-w-5xl w-full mx-auto flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div
              className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0"
              style={{
                backgroundColor: 'var(--bg-elevated)',
                border: '1px solid var(--border-hover)',
                boxShadow: 'var(--inner-highlight)',
              }}
            >
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <rect x="3" y="12" width="4" height="9" rx="1.2" fill="currentColor" opacity="0.45" />
                <rect x="10" y="7" width="4" height="14" rx="1.2" fill="currentColor" opacity="0.72" />
                <rect x="17" y="3" width="4" height="18" rx="1.2" fill="currentColor" />
              </svg>
            </div>
            <div>
              <div className="sw-display text-[15px] font-bold tracking-[-0.02em] leading-none">
                StockWise
              </div>
              <div className="text-[11px] font-medium mt-0.5 leading-none" style={{ color: 'var(--text-secondary)' }}>
                Inventory Intelligence
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={onToggleTheme}
            className="sw-btn px-3 py-1.5 rounded-lg text-xs font-medium flex items-center gap-1.5 cursor-pointer"
            style={{
              backgroundColor: 'var(--bg-surface)',
              border: '1px solid var(--border-subtle)',
              color: 'var(--text-primary)',
            }}
            aria-label="Toggle dark and light theme"
          >
            {theme === 'dark' ? (
              <>
                <Sun size={14} style={{ color: 'var(--accent-platinum)' }} />
                <span>Light Theme</span>
              </>
            ) : (
              <>
                <Moon size={14} style={{ color: 'var(--accent-platinum)' }} />
                <span>Dark Theme</span>
              </>
            )}
          </button>
        </div>

        {/* Center Sign-In Card */}
        <main className="w-full max-w-[420px] mx-auto my-8">
          <div className="sw-card p-6 sm:p-7 space-y-6">
            <div className="space-y-1.5 text-center sm:text-left">
              <h1 className="sw-display text-xl sm:text-[22px] font-semibold tracking-[-0.02em]">
                Sign in to StockWise
              </h1>
              <p className="text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                Access ledger-reconciled inventory health, statistical replenishment, and supplier performance analytics.
              </p>
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-lg px-3.5 py-2.5 text-xs"
                style={{
                  backgroundColor: 'rgba(229, 122, 122, 0.12)',
                  border: '1px solid rgba(229, 122, 122, 0.28)',
                  color: 'var(--status-critical)',
                }}
              >
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="login-email"
                  className="block text-[11px] font-medium uppercase tracking-[0.06em]"
                  style={{ color: 'var(--text-secondary)' }}
                >
                  Workspace Email
                </label>
                <div className="relative">
                  <Mail
                    size={15}
                    className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                    style={{ color: 'var(--text-muted)' }}
                  />
                  <input
                    id="login-email"
                    type="email"
                    autoComplete="username"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="analyst@stockwise.demo"
                    className="w-full h-10 pl-9 pr-3 rounded-lg text-sm outline-none transition-colors"
                    style={{
                      backgroundColor: 'var(--bg-elevated)',
                      border: '1px solid var(--border-subtle)',
                      color: 'var(--text-primary)',
                    }}
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="login-password"
                  className="block text-[11px] font-medium uppercase tracking-[0.06em]"
                  style={{ color: 'var(--text-secondary)' }}
                >
                  Password
                </label>
                <div className="relative">
                  <Lock
                    size={15}
                    className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                    style={{ color: 'var(--text-muted)' }}
                  />
                  <input
                    id="login-password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter password"
                    className="w-full h-10 pl-9 pr-10 rounded-lg text-sm outline-none transition-colors"
                    style={{
                      backgroundColor: 'var(--bg-elevated)',
                      border: '1px solid var(--border-subtle)',
                      color: 'var(--text-primary)',
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 rounded cursor-pointer"
                    style={{ color: 'var(--text-secondary)' }}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                  >
                    {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between text-xs">
                <label className="inline-flex items-center gap-2 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={remember}
                    onChange={(e) => setRemember(e.target.checked)}
                    className="rounded cursor-pointer"
                  />
                  <span style={{ color: 'var(--text-secondary)' }}>Keep me signed in</span>
                </label>
                <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  Demo Workspace
                </span>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="sw-btn w-full h-10 rounded-lg text-xs font-semibold flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60"
                style={{
                  backgroundColor: 'var(--accent-soft)',
                  border: '1px solid var(--border-hover)',
                  color: 'var(--accent-platinum-strong)',
                }}
              >
                {submitting ? 'Signing in...' : 'Sign In'}
                {!submitting && <ArrowRight size={14} />}
              </button>
            </form>

            {/* Quick Demo Account Access */}
            <div className="pt-4 border-t space-y-2.5" style={{ borderColor: 'var(--border-subtle)' }}>
              <div className="flex items-center justify-between text-[11px]">
                <span className="font-semibold uppercase tracking-[0.06em]" style={{ color: 'var(--text-secondary)' }}>
                  Quick Demo Access
                </span>
                <span style={{ color: 'var(--text-muted)' }}>1-click sign-in</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => quickLogin('analyst@stockwise.demo')}
                  className="sw-btn px-3 py-2 rounded-lg text-left cursor-pointer"
                  style={{
                    backgroundColor: 'var(--bg-elevated)',
                    border: '1px solid var(--border-subtle)',
                  }}
                >
                  <div className="flex items-center gap-1.5 text-xs font-semibold" style={{ color: 'var(--text-primary)' }}>
                    <UserCheck size={13} style={{ color: 'var(--status-success)' }} />
                    Demo Analyst
                  </div>
                  <div className="text-[10.5px] mt-0.5 truncate" style={{ color: 'var(--text-secondary)' }}>
                    analyst@stockwise.demo
                  </div>
                </button>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => quickLogin('lead@stockwise.demo')}
                  className="sw-btn px-3 py-2 rounded-lg text-left cursor-pointer"
                  style={{
                    backgroundColor: 'var(--bg-elevated)',
                    border: '1px solid var(--border-subtle)',
                  }}
                >
                  <div className="flex items-center gap-1.5 text-xs font-semibold" style={{ color: 'var(--text-primary)' }}>
                    <UserCheck size={13} style={{ color: 'var(--status-info)' }} />
                    Supply Chain Lead
                  </div>
                  <div className="text-[10.5px] mt-0.5 truncate" style={{ color: 'var(--text-secondary)' }}>
                    lead@stockwise.demo
                  </div>
                </button>
              </div>
            </div>
          </div>
        </main>

        {/* Synthetic Disclosure Footer */}
        <footer className="max-w-5xl w-full mx-auto flex flex-wrap items-center justify-center gap-2 text-[11px] text-center" style={{ color: 'var(--text-muted)' }}>
          <ShieldCheck size={13} style={{ color: 'var(--accent-platinum)' }} />
          <span>
            Deterministic synthetic retail dataset (seed=42, 2025-01-01 to 2025-12-31) plus isolated CSV/XLSX import staging.
          </span>
        </footer>
      </div>
    </>
  );
}
