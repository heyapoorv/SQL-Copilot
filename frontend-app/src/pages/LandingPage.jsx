import { useState } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Database,
  HardDrive,
  Braces,
  Table2,
  ShieldCheck,
  BarChart3,
  Undo2,
  ArrowRight,
  Lock,
  Mail,
  User,
  Terminal,
} from 'lucide-react';
import { toast } from 'react-hot-toast';
import { authService } from '../services/authService';
import { useAppStore } from '../store/useAppStore';

const ENGINES = [
  { name: 'PostgreSQL', version: 'v16', badge: 'AST + RLS Guard', icon: Database, color: 'text-primary' },
  { name: 'MySQL', version: '8.0', badge: 'InnoDB Snapshots', icon: HardDrive, color: 'text-primary' },
  { name: 'MongoDB', version: '7.0', badge: 'MQL Pipelines', icon: Braces, color: 'text-success' },
  { name: 'DuckDB', version: '1.1', badge: 'CSV / XLS / Parquet', icon: Table2, color: 'text-warning' },
];

const FEATURES = [
  {
    icon: ShieldCheck,
    title: 'AST Guardrails & HITL Approval',
    desc: 'Every generated query is parsed into an AST before execution. Destructive writes pause automatically for Human-in-the-Loop sign-off.',
    badgeClass: 'bg-warning/15 border-warning/30 text-warning',
  },
  {
    icon: Undo2,
    title: 'Pre-Write Backups & Rollback',
    desc: 'Targeted row snapshots are captured prior to every approved mutation, enabling instant single-click rollback if metrics drift.',
    badgeClass: 'bg-success/15 border-success/30 text-success',
  },
  {
    icon: BarChart3,
    title: 'Auto-Charts & Business Rules',
    desc: 'Result sets render automatically as KPI cards, bar/line charts, and CSV exports, grounded in your workspace glossary and metrics.',
    badgeClass: 'bg-accent/15 border-accent/30 text-purple-200',
  },
];

export default function LandingPage() {
  const { authToken, setAuthSession } = useAppStore();
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();

  const [mode, setMode] = useState('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');

  const destination = location.state?.from || '/app';

  const authMutation = useMutation({
    mutationFn: () =>
      mode === 'login'
        ? authService.login({ email, password })
        : authService.register({ email, password, full_name: fullName }),
    onSuccess: (res) => {
      setAuthSession(res.access_token, res.user, res.workspaces);
      queryClient.invalidateQueries();
      toast.success(
        mode === 'login' ? `Welcome back, ${res.user.full_name}!` : 'Workspace created!'
      );
      navigate(destination, { replace: true });
    },
  });

  if (authToken) {
    return <Navigate to="/app" replace />;
  }

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!email.trim() || !password) return;
    if (mode === 'register' && !fullName.trim()) return;
    authMutation.mutate();
  };

  return (
    <div className="min-h-screen bg-background text-on-background relative overflow-x-hidden flex flex-col">
      {/* Subtle Ambient Background */}
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 overflow-hidden">
        <div className="absolute -top-40 left-1/4 w-[640px] h-[480px] rounded-full bg-primary/10 blur-3xl" />
        <div className="absolute top-20 right-1/4 w-[520px] h-[420px] rounded-full bg-accent/10 blur-3xl" />
      </div>

      {/* Top Glass Navbar */}
      <header className="sticky top-0 z-30 h-16 bg-surface/80 backdrop-blur-md border-b border-white/10">
        <div className="max-w-7xl mx-auto h-full px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-primary/20 border border-primary/40 flex items-center justify-center text-primary">
              <Terminal className="w-4 h-4" />
            </div>
            <span className="text-lg font-semibold text-white tracking-tight">SQL Copilot</span>
            <span className="inline-flex items-center px-2 py-0.5 rounded-full bg-accent/15 border border-accent/30 text-purple-200 text-[11px] font-semibold tracking-wider uppercase">
              Enterprise
            </span>
          </div>

          <nav className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setMode('login')}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
                mode === 'login' ? 'text-white bg-white/10' : 'text-on-surface hover:text-white hover:bg-white/5'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => setMode('register')}
              className="px-4 py-2 rounded-lg text-sm font-medium bg-primary-hover hover:bg-primary text-white transition-colors"
            >
              Create Workspace
            </button>
          </nav>
        </div>
      </header>

      {/* Hero + Auth Split */}
      <main className="relative z-10 flex-1 max-w-7xl w-full mx-auto px-6 py-10 flex flex-col justify-center gap-12">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
          {/* Left Pitch */}
          <section className="lg:col-span-7 flex flex-col items-start gap-6">
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-card/85 backdrop-blur-md border border-white/10">
              <span className="w-2 h-2 rounded-full bg-primary" aria-hidden="true" />
              <span className="text-xs font-medium text-blue-100">
                Universal AI Copilot for SQL, MongoDB & Uploaded Datasets
              </span>
            </div>

            <h1 className="text-3xl sm:text-5xl font-bold text-white tracking-tight leading-[1.14]">
              Ask your databases anything. Approve every change.
            </h1>

            <p className="text-base text-on-surface max-w-xl leading-relaxed">
              Translate natural language into AST-validated SQL and MQL across connected clusters and local files.
              Enforce Human-in-the-Loop write approvals with automatic pre-write snapshots and one-click rollback.
            </p>

            {/* 4-Card Engine Strip */}
            <div className="w-full grid grid-cols-2 sm:grid-cols-4 gap-4 pt-2">
              {ENGINES.map((eng) => (
                <article
                  key={eng.name}
                  className="glass-card-interactive p-4 flex flex-col gap-1"
                >
                  <div className="flex items-center justify-between">
                    <eng.icon className={`w-5 h-5 ${eng.color}`} />
                    <span className="font-mono text-xs text-on-card">{eng.version}</span>
                  </div>
                  <h2 className="text-[15px] font-semibold text-white mt-1">{eng.name}</h2>
                  <p className="text-xs text-on-card">{eng.badge}</p>
                </article>
              ))}
            </div>
          </section>

          {/* Right Auth Card */}
          <section className="lg:col-span-5">
            <div className="glass-card p-8 shadow-2xl flex flex-col gap-6">
              {/* Segmented Toggle */}
              <div className="grid grid-cols-2 p-1 rounded-lg bg-surface border border-white/10" role="tablist">
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'login'}
                  onClick={() => setMode('login')}
                  className={`py-2 rounded text-center text-sm font-medium transition-colors ${
                    mode === 'login' ? 'bg-surface-high text-white' : 'text-on-card hover:text-white'
                  }`}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'register'}
                  onClick={() => setMode('register')}
                  className={`py-2 rounded text-center text-sm font-medium transition-colors ${
                    mode === 'register' ? 'bg-surface-high text-white' : 'text-on-card hover:text-white'
                  }`}
                >
                  Register
                </button>
              </div>

              <form onSubmit={handleSubmit} className="flex flex-col gap-4">
                {mode === 'register' && (
                  <label className="flex flex-col gap-1.5">
                    <span className="text-xs font-medium text-on-surface">Full Name</span>
                    <div className="relative flex items-center">
                      <User className="w-4 h-4 text-on-card absolute left-3 pointer-events-none" />
                      <input
                        type="text"
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        required
                        placeholder="Alex Morgan"
                        className="w-full rounded-lg bg-surface border border-white/10 pl-10 pr-4 py-2.5 text-sm text-white placeholder:text-on-card focus:border-primary focus:ring-1 focus:ring-primary focus:outline-none"
                      />
                    </div>
                  </label>
                )}

                <label className="flex flex-col gap-1.5">
                  <span className="text-xs font-medium text-on-surface">Work Email</span>
                  <div className="relative flex items-center">
                    <Mail className="w-4 h-4 text-on-card absolute left-3 pointer-events-none" />
                    <input
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      required
                      placeholder="you@company.com"
                      className="w-full rounded-lg bg-surface border border-white/10 pl-10 pr-4 py-2.5 text-sm text-white placeholder:text-on-card focus:border-primary focus:ring-1 focus:ring-primary focus:outline-none"
                    />
                  </div>
                </label>

                <label className="flex flex-col gap-1.5">
                  <span className="text-xs font-medium text-on-surface">Password</span>
                  <div className="relative flex items-center">
                    <Lock className="w-4 h-4 text-on-card absolute left-3 pointer-events-none" />
                    <input
                      type="password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      required
                      minLength={6}
                      placeholder="Minimum 6 characters"
                      className="w-full rounded-lg bg-surface border border-white/10 pl-10 pr-4 py-2.5 text-sm text-white placeholder:text-on-card focus:border-primary focus:ring-1 focus:ring-primary focus:outline-none"
                    />
                  </div>
                </label>

                <button
                  type="submit"
                  disabled={authMutation.isPending}
                  className="mt-1 w-full inline-flex items-center justify-center gap-2 px-4 py-3 rounded-lg bg-primary-hover hover:bg-primary text-white text-sm font-medium transition-colors disabled:opacity-50"
                >
                  <span>
                    {authMutation.isPending
                      ? 'Authenticating...'
                      : mode === 'login'
                        ? 'Enter Workspace'
                        : 'Create Workspace & Continue'}
                  </span>
                  <ArrowRight className="w-4 h-4" />
                </button>
              </form>

              <div className="pt-3 border-t border-white/10 flex items-center justify-between text-xs text-on-card">
                <span>JWT Auth · Workspace RBAC</span>
                <span className="font-mono text-success">AST + HITL Guarded</span>
              </div>
            </div>
          </section>
        </div>

        {/* Bottom 3-Column Feature Row */}
        <section className="grid grid-cols-1 md:grid-cols-3 gap-6 items-stretch">
          {FEATURES.map((f) => (
            <article key={f.title} className="glass-card-interactive h-full p-6 flex flex-col gap-2.5">
              <div className={`w-9 h-9 rounded-lg border flex items-center justify-center ${f.badgeClass}`}>
                <f.icon className="w-5 h-5" />
              </div>
              <h3 className="text-lg font-semibold text-white">{f.title}</h3>
              <p className="text-sm text-on-card leading-relaxed">{f.desc}</p>
            </article>
          ))}
        </section>
      </main>
    </div>
  );
}
