import { useEffect, useState } from 'react';
import { Outlet } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Mail, Check, X } from 'lucide-react';
import { toast } from 'react-hot-toast';
import Sidebar from '../components/Sidebar';
import Navbar from '../components/Navbar';
import CommandPalette from '../components/CommandPalette';
import { useAppStore } from '../store/useAppStore';
import { authService } from '../services/authService';
import { workspaceService } from '../services/workspaceService';

export default function DashboardLayout() {
  const [paletteOpen, setPaletteOpen] = useState(false);
  const { authToken, currentUser, setAuthSession, setWorkspaces, setActiveConnection, clearConversation } =
    useAppStore();
  const queryClient = useQueryClient();

  const { data: meData } = useQuery({
    queryKey: ['authMe', authToken],
    queryFn: authService.getMe,
    enabled: Boolean(authToken),
  });

  useEffect(() => {
    if (!meData) return;
    if (
      currentUser &&
      (Boolean(currentUser.is_superuser) !== Boolean(meData.is_superuser) ||
        currentUser.role !== meData.role ||
        currentUser.tenant_id !== meData.tenant_id)
    ) {
      setAuthSession(
        authToken,
        {
          ...currentUser,
          id: meData.user_id || currentUser.id,
          email: meData.email || currentUser.email,
          full_name: meData.full_name || currentUser.full_name,
          tenant_id: meData.tenant_id,
          role: meData.role,
          is_superuser: Boolean(meData.is_superuser),
        },
        meData.workspaces
      );
    } else if (meData.workspaces) {
      setWorkspaces(meData.workspaces);
    }
  }, [meData, authToken, currentUser, setAuthSession, setWorkspaces]);

  const { data: myInvitesData } = useQuery({
    queryKey: ['myInvites', currentUser?.id],
    queryFn: workspaceService.listMyInvites,
    enabled: Boolean(authToken),
    refetchInterval: 10000,
  });

  const acceptInviteMutation = useMutation({
    mutationFn: async (invite) => {
      const accepted = await workspaceService.acceptInvite(invite.id);
      const switched = await workspaceService.switchWorkspace(invite.workspace_id);
      return { accepted, switched };
    },
    onSuccess: ({ accepted, switched }) => {
      if (switched?.access_token) {
        setAuthSession(switched.access_token, switched.user, switched.workspaces);
        setActiveConnection('default');
        clearConversation();
      } else if (accepted?.workspaces) {
        setWorkspaces(accepted.workspaces);
      }
      queryClient.invalidateQueries();
      toast.success(`Joined "${accepted.workspace_name}" as ${accepted.role}!`);
    },
  });

  const declineInviteMutation = useMutation({
    mutationFn: workspaceService.declineInvite,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['myInvites'] });
      toast.success('Invitation declined.');
    },
  });

  useEffect(() => {
    const onKeyDown = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const myInvites = myInvitesData?.invites || [];

  return (
    <div className="flex h-screen w-full bg-background overflow-hidden text-on-background">
      <Sidebar />
      <div className="flex-1 flex flex-col relative overflow-hidden">
        <Navbar onOpenPalette={() => setPaletteOpen(true)} />
        {myInvites.length > 0 && (
          <div className="bg-primary/15 border-b border-primary/30 px-6 py-2.5 flex flex-col gap-2">
            {myInvites.map((inv) => (
              <div key={inv.id} className="flex flex-wrap items-center justify-between gap-3 text-xs">
                <div className="flex items-center gap-2 text-blue-100">
                  <Mail className="w-4 h-4 text-primary shrink-0" />
                  <span>
                    Workspace invitation to <strong className="text-white">{inv.workspace_name}</strong>{' '}
                    as <span className="font-mono text-primary uppercase">{inv.role}</span>
                    {inv.invited_by_email ? ` (invited by ${inv.invited_by_email})` : ''}
                  </span>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    onClick={() => acceptInviteMutation.mutate(inv)}
                    disabled={acceptInviteMutation.isPending}
                    className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-emerald-600 hover:bg-success text-white font-semibold transition-colors disabled:opacity-50"
                  >
                    <Check className="w-3.5 h-3.5" />
                    Accept &amp; Join
                  </button>
                  <button
                    onClick={() => declineInviteMutation.mutate(inv.id)}
                    disabled={declineInviteMutation.isPending}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-surface hover:bg-outline border border-white/10 text-on-surface transition-colors disabled:opacity-50"
                  >
                    <X className="w-3.5 h-3.5" />
                    Decline
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
        <main className="flex-1 overflow-auto">
          <Outlet />
        </main>
      </div>
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
    </div>
  );
}
