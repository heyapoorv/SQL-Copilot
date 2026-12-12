import { useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  MessageSquare,
  BarChart2,
  Database,
  History,
  Network,
  Settings,
  ShieldCheck,
  LogOut,
  Plus,
  Terminal,
} from 'lucide-react';
import { toast } from 'react-hot-toast';
import { cn } from '../utils/cn';
import { useAppStore } from '../store/useAppStore';
import { workspaceService } from '../services/workspaceService';

const navItems = [
  { name: 'AI Chat', icon: MessageSquare, path: '/app' },
  { name: 'Dashboard', icon: BarChart2, path: '/dashboard' },
  { name: 'Database Explorer', icon: Database, path: '/database' },
  { name: 'Query History', icon: History, path: '/history' },
  { name: 'AI Workflow', icon: Network, path: '/workflow' },
  { name: 'Settings', icon: Settings, path: '/settings' },
];

export default function Sidebar() {
  const {
    currentUser,
    workspaces,
    setAuthSession,
    setWorkspaces,
    setActiveConnection,
    clearConversation,
    logout,
  } = useAppStore();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [creatingWs, setCreatingWs] = useState(false);
  const [newWsName, setNewWsName] = useState('');

  const { data: wsData } = useQuery({
    queryKey: ['workspaces', currentUser?.tenant_id],
    queryFn: workspaceService.listWorkspaces,
    refetchInterval: 30000,
  });

  const canViewAdmin = currentUser?.role === 'admin' || currentUser?.is_superuser;
  const visibleNavItems = canViewAdmin
    ? [...navItems, { name: 'Admin & Audit', icon: ShieldCheck, path: '/admin' }]
    : navItems;

  const workspaceList = wsData?.workspaces || workspaces || [];
  const activeWsId = wsData?.active_workspace_id || currentUser?.tenant_id || 'default';

  const switchMutation = useMutation({
    mutationFn: workspaceService.switchWorkspace,
    onSuccess: (res) => {
      setAuthSession(res.access_token, res.user, res.workspaces);
      setActiveConnection('default');
      clearConversation();
      queryClient.invalidateQueries();
      toast.success('Switched workspace.');
    },
  });

  const createWsMutation = useMutation({
    mutationFn: workspaceService.createWorkspace,
    onSuccess: (res) => {
      setWorkspaces(res.workspaces);
      setNewWsName('');
      setCreatingWs(false);
      if (res.workspace?.id) {
        switchMutation.mutate(res.workspace.id);
      }
    },
  });

  const initials = currentUser?.full_name
    ? currentUser.full_name
        .split(' ')
        .map((n) => n[0])
        .join('')
        .slice(0, 2)
        .toUpperCase()
    : 'U';

  const handleLogout = () => {
    logout();
    queryClient.clear();
    navigate('/', { replace: true });
  };

  return (
    <aside className="w-[260px] h-full bg-surface border-r border-white/10 flex flex-col justify-between flex-shrink-0 z-20">
      <div className="flex flex-col gap-5 p-4 overflow-y-auto flex-1">
        {/* Brand Header */}
        <div className="flex items-center gap-2.5 px-1 pt-1">
          <div className="w-8 h-8 rounded-lg bg-primary/20 border border-primary/40 flex items-center justify-center text-primary">
            <Terminal className="w-4 h-4" />
          </div>
          <h1 className="text-lg font-semibold text-white tracking-tight">SQL Copilot</h1>
        </div>

        {/* Workspace Switcher */}
        <div className="space-y-2">
          <div className="flex items-center gap-1.5">
            <div className="relative flex-1 flex items-center bg-card border border-white/10 hover:border-white/20 rounded-lg px-2.5 py-2 transition-colors">
              <span className="w-2 h-2 rounded-full bg-primary shrink-0 mr-2" />
              <select
                value={activeWsId}
                onChange={(e) => {
                  if (e.target.value && e.target.value !== activeWsId) {
                    switchMutation.mutate(e.target.value);
                  }
                }}
                disabled={switchMutation.isPending}
                aria-label="Workspace Switcher"
                className="w-full bg-transparent text-xs font-medium text-white focus:outline-none cursor-pointer pr-1"
              >
                {workspaceList.length === 0 ? (
                  <option value={activeWsId} className="bg-surface text-white">Default Workspace</option>
                ) : (
                  workspaceList.map((ws) => (
                    <option key={ws.id} value={ws.id} className="bg-surface text-white">
                      {ws.name} ({ws.role})
                    </option>
                  ))
                )}
              </select>
            </div>
            <button
              onClick={() => setCreatingWs((v) => !v)}
              className="w-9 h-9 shrink-0 rounded-lg bg-card border border-white/10 hover:border-primary/50 flex items-center justify-center text-on-surface hover:text-white transition-colors"
              title="New Workspace"
              aria-label="New Workspace"
            >
              <Plus className="w-4 h-4" />
            </button>
          </div>

          {creatingWs && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (newWsName.trim()) {
                  createWsMutation.mutate({ name: newWsName.trim() });
                }
              }}
              className="flex gap-1.5"
            >
              <input
                type="text"
                value={newWsName}
                onChange={(e) => setNewWsName(e.target.value)}
                placeholder="Workspace name..."
                className="flex-1 min-w-0 bg-background border border-white/10 rounded-lg px-2.5 py-1.5 text-xs text-white focus:border-primary focus:outline-none"
              />
              <button
                type="submit"
                disabled={!newWsName.trim() || createWsMutation.isPending}
                className="px-2.5 py-1.5 rounded-lg bg-primary-hover hover:bg-primary text-white text-xs font-semibold disabled:opacity-50"
              >
                Add
              </button>
            </form>
          )}
        </div>

        {/* Navigation Links */}
        <nav aria-label="Workspace navigation" className="flex flex-col gap-1">
          {visibleNavItems.map((item) => (
            <NavLink
              key={item.name}
              to={item.path}
              className={({ isActive }) =>
                cn(
                  'flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors duration-100 group',
                  isActive
                    ? 'bg-primary/15 border border-primary/30 text-blue-100'
                    : 'text-on-surface hover:text-white hover:bg-white/5 border border-transparent'
                )
              }
            >
              {({ isActive }) => (
                <>
                  <item.icon
                    className={cn(
                      'w-[18px] h-[18px]',
                      isActive ? 'text-primary' : 'text-on-card group-hover:text-white'
                    )}
                  />
                  <span>{item.name}</span>
                </>
              )}
            </NavLink>
          ))}
        </nav>
      </div>

      {/* Bottom User Profile Card */}
      <div className="p-4 border-t border-white/10">
        <div className="flex items-center justify-between gap-2 p-2.5 rounded-xl bg-card/80 border border-white/10">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-9 h-9 rounded-full bg-primary/25 border border-primary/40 flex items-center justify-center text-blue-100 font-semibold text-xs shrink-0">
              {initials}
            </div>
            <div className="min-w-0">
              <p className="text-xs font-medium text-white truncate">
                {currentUser?.full_name || 'Account'}
              </p>
              <p className="text-[11px] text-on-card truncate">
                {currentUser?.role || 'analyst'} · {currentUser?.email || ''}
              </p>
            </div>
          </div>

          <button
            onClick={handleLogout}
            className="p-1.5 rounded-lg hover:bg-white/5 text-on-card hover:text-white shrink-0 transition-colors"
            title="Sign Out"
            aria-label="Sign Out"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </div>
    </aside>
  );
}
