import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { X, LogIn, UserPlus } from 'lucide-react';
import { toast } from 'react-hot-toast';
import { authService } from '../services/authService';
import { useAppStore } from '../store/useAppStore';

export default function AuthModal() {
  const { isAuthModalOpen, setAuthModalOpen, setAuthSession } = useAppStore();
  const queryClient = useQueryClient();
  const [mode, setMode] = useState('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');

  const authMutation = useMutation({
    mutationFn: () =>
      mode === 'login'
        ? authService.login({ email, password })
        : authService.register({ email, password, full_name: fullName }),
    onSuccess: (res) => {
      setAuthSession(res.access_token, res.user);
      setAuthModalOpen(false);
      setPassword('');
      queryClient.invalidateQueries();
      toast.success(mode === 'login' ? `Welcome back, ${res.user.full_name}!` : 'Account created!');
    },
  });

  if (!isAuthModalOpen) return null;

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!email.trim() || !password) return;
    if (mode === 'register' && !fullName.trim()) return;
    authMutation.mutate();
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="glass-card max-w-md w-full p-6 border border-white/10 space-y-5 relative">
        <button
          onClick={() => setAuthModalOpen(false)}
          className="absolute top-4 right-4 text-on-card hover:text-white"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="flex items-center gap-2">
          {mode === 'login' ? (
            <LogIn className="w-5 h-5 text-primary" />
          ) : (
            <UserPlus className="w-5 h-5 text-primary" />
          )}
          <h2 className="text-xl font-bold text-white">
            {mode === 'login' ? 'Sign In to SQL Copilot' : 'Create Account'}
          </h2>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === 'register' && (
            <div>
              <label className="block text-xs text-on-card mb-1">Full Name</label>
              <input
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                required
                placeholder="Jane Doe"
                className="w-full bg-black/20 border border-white/10 rounded-lg px-3 py-2 text-sm text-white focus:border-primary focus:outline-none"
              />
            </div>
          )}

          <div>
            <label className="block text-xs text-on-card mb-1">Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              placeholder="you@company.com"
              className="w-full bg-black/20 border border-white/10 rounded-lg px-3 py-2 text-sm text-white focus:border-primary focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs text-on-card mb-1">Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={6}
              placeholder="At least 6 characters"
              className="w-full bg-black/20 border border-white/10 rounded-lg px-3 py-2 text-sm text-white focus:border-primary focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={authMutation.isPending}
            className="w-full py-2.5 rounded-xl bg-primary hover:bg-primary-hover text-white font-semibold text-sm disabled:opacity-50"
          >
            {authMutation.isPending
              ? 'Please wait...'
              : mode === 'login'
                ? 'Sign In'
                : 'Create Account'}
          </button>
        </form>

        <div className="text-center text-xs text-on-card">
          {mode === 'login' ? (
            <>
              Need an account?{' '}
              <button
                type="button"
                onClick={() => setMode('register')}
                className="text-primary hover:underline font-medium"
              >
                Register
              </button>
            </>
          ) : (
            <>
              Already have an account?{' '}
              <button
                type="button"
                onClick={() => setMode('login')}
                className="text-primary hover:underline font-medium"
              >
                Sign In
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
