import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ShieldCheck,
  Users,
  ScrollText,
  Globe,
  CheckCircle2,
  XCircle,
  Undo2,
  Trash2,
  UserPlus,
  Mail,
  Search,
  RefreshCw,
} from 'lucide-react';
import { toast } from 'react-hot-toast';
import { useAppStore } from '../store/useAppStore';
import { adminService } from '../services/adminService';
import { workspaceService } from '../services/workspaceService';
import { chatService } from '../services/chatService';

export default function AdminConsole() {
  const { currentUser } = useAppStore();
  const queryClient = useQueryClient();

  const isAdmin = currentUser?.role === 'admin';
  const isSuper = Boolean(currentUser?.is_superuser);
  const activeWsId = currentUser?.tenant_id || 'default';

  const [tab, setTab] = useState(isAdmin ? 'approvals' : 'platform');
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState('analyst');
  const [auditSearch, setAuditSearch] = useState('');
  const [actingId, setActingId] = useState(null);

  const { data: pendingData, refetch: refetchPending } = useQuery({
    queryKey: ['pendingWrites', activeWsId],
    queryFn: chatService.listPendingActions,
    enabled: isAdmin,
    refetchInterval: 10000,
  });

  const { data: membersData } = useQuery({
    queryKey: ['workspaceMembers', activeWsId],
    queryFn: () => workspaceService.listMembers(activeWsId),
    enabled: Boolean(currentUser),
  });

  const { data: auditData, isLoading: loadingAudit } = useQuery({
    queryKey: ['workspaceAudit', activeWsId, auditSearch],
    queryFn: () => adminService.getWorkspaceAuditLogs({ action: auditSearch.trim() || undefined }),
    enabled: isAdmin && tab === 'audit',
  });

  const { data: platformOverview } = useQuery({
    queryKey: ['platformOverview'],
    queryFn: adminService.getPlatformOverview,
    enabled: isSuper && tab === 'platform',
  });

  const { data: platformUsers } = useQuery({
    queryKey: ['platformUsers'],
    queryFn: adminService.listPlatformUsers,
    enabled: isSuper && tab === 'platform',
  });

  const { data: globalAudit } = useQuery({
    queryKey: ['globalAudit', auditSearch],
    queryFn: () => adminService.getGlobalAuditLogs({ action: auditSearch.trim() || undefined }),
    enabled: isSuper && tab === 'platform',
  });

  const inviteMutation = useMutation({
    mutationFn: (payload) => workspaceService.inviteMember(activeWsId, payload),
    onSuccess: (res) => {
      setInviteEmail('');
      if (res.status === 'updated_member') {
        toast.success(`Updated ${res.member.email} to ${res.member.role}.`);
      } else {
        toast.success(`Invitation sent to ${res.invite?.email || 'teammate'}. They can accept it from their banner once signed in.`);
      }
      queryClient.invalidateQueries({ queryKey: ['workspaceMembers', activeWsId] });
      queryClient.invalidateQueries({ queryKey: ['workspaceAudit', activeWsId] });
      queryClient.invalidateQueries({ queryKey: ['myInvites'] });
    },
  });

  const roleMutation = useMutation({
    mutationFn: ({ userId, role }) => workspaceService.updateMemberRole(activeWsId, userId, { role }),
    onSuccess: (res) => {
      toast.success(`Updated role to ${res.role}.`);
      queryClient.invalidateQueries({ queryKey: ['workspaceMembers', activeWsId] });
      queryClient.invalidateQueries({ queryKey: ['workspaceAudit', activeWsId] });
    },
  });

  const removeMemberMutation = useMutation({
    mutationFn: (userId) => workspaceService.removeMember(activeWsId, userId),
    onSuccess: () => {
      toast.success('Member removed from workspace.');
      queryClient.invalidateQueries({ queryKey: ['workspaceMembers', activeWsId] });
      queryClient.invalidateQueries({ queryKey: ['workspaceAudit', activeWsId] });
    },
  });

  const revokeInviteMutation = useMutation({
    mutationFn: (inviteId) => workspaceService.revokeInvite(activeWsId, inviteId),
    onSuccess: () => {
      toast.success('Pending invite revoked.');
      queryClient.invalidateQueries({ queryKey: ['workspaceMembers', activeWsId] });
    },
  });

  const handleHitlDecision = async (actionId, kind) => {
    setActingId(actionId);
    try {
      if (kind === 'confirm') {
        const res = await chatService.confirmWrite(actionId, { confirm_unfiltered: false });
        toast.success(`Approved & executed (${res.affected_rows} row(s)).`);
      } else if (kind === 'reject') {
        await chatService.rejectWrite(actionId);
        toast.success('Proposed write rejected.');
      } else if (kind === 'rollback') {
        const res = await chatService.rollbackWrite(actionId);
        toast.success(`Rolled back ${res.restored_rows} row(s).`);
      }
      refetchPending();
      queryClient.invalidateQueries({ queryKey: ['workspaceAudit', activeWsId] });
    } catch {
      // handled by axios error interceptor
    } finally {
      setActingId(null);
    }
  };

  if (!isAdmin && !isSuper) {
    return (
      <div className="p-8 h-full bg-background flex items-center justify-center">
        <div className="glass-card p-8 max-w-md text-center space-y-2">
          <ShieldCheck className="w-10 h-10 text-warning mx-auto" />
          <h2 className="text-lg font-semibold text-white">Administrator Access Required</h2>
          <p className="text-xs text-on-card">
            Your current role in this workspace is <span className="font-mono text-white">{currentUser?.role}</span>.
            Ask a workspace admin to grant access.
          </p>
        </div>
      </div>
    );
  }

  const actions = pendingData?.actions || [];
  const members = membersData?.members || [];
  const pendingInvites = membersData?.pending_invites || [];
  const auditLogs = auditData?.logs || [];

  const tabs = [
    ...(isAdmin
      ? [
          {
            id: 'approvals',
            label: `HITL Queue (${actions.filter((a) => a.status === 'pending').length})`,
            icon: ShieldCheck,
          },
          { id: 'team', label: `Team & Invites (${members.length})`, icon: Users },
          { id: 'audit', label: 'Workspace Audit', icon: ScrollText },
        ]
      : []),
    ...(isSuper ? [{ id: 'platform', label: 'Platform Monitor', icon: Globe }] : []),
  ];

  return (
    <div className="p-6 lg:p-8 h-full overflow-y-auto bg-background">
      <div className="max-w-6xl mx-auto space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-white tracking-tight">Admin &amp; Governance</h1>
            <p className="text-sm text-on-card mt-0.5">
              Approve HITL write proposals, manage workspace roles and invitations, and monitor audit logs.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span className="px-2.5 py-1 rounded-full bg-primary/15 border border-primary/30 font-mono text-xs text-blue-100 uppercase">
              Role: {currentUser?.role}
            </span>
            {isSuper && (
              <span className="px-2.5 py-1 rounded-full bg-accent/15 border border-accent/30 font-mono text-xs text-purple-200 uppercase">
                Super-Admin
              </span>
            )}
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-white/10 pb-3">
          {tabs.map((t) => {
            const Icon = t.icon;
            const active = tab === t.id;
            return (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium transition-colors ${
                  active
                    ? 'bg-primary/15 border border-primary/30 text-blue-100'
                    : 'bg-surface border border-white/10 text-on-card hover:text-white'
                }`}
              >
                <Icon className="w-4 h-4" />
                <span>{t.label}</span>
              </button>
            );
          })}
        </div>

        {/* TAB 1: HITL Write Approval Queue */}
        {tab === 'approvals' && isAdmin && (
          <section className="space-y-4">
            <div className="flex items-center justify-between">
              <p className="text-xs text-on-card">
                Only workspace <span className="text-white font-semibold">Admins</span> can approve, execute, or roll back mutations.
              </p>
              <button
                onClick={() => refetchPending()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-surface border border-white/10 text-xs text-on-surface hover:text-white"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Refresh
              </button>
            </div>

            {actions.length === 0 ? (
              <div className="glass-card p-10 text-center text-sm text-on-card">
                No HITL write requests recorded in this workspace yet.
              </div>
            ) : (
              <div className="space-y-3">
                {actions.map((act) => (
                  <article key={act.action_id} className="glass-card p-5 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="px-2 py-0.5 rounded bg-warning/15 border border-warning/30 font-mono text-xs text-warning">
                          {act.operation_type}
                        </span>
                        <span className="font-mono text-xs text-white">{act.target_table || '—'}</span>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[11px] font-mono uppercase ${
                            act.status === 'pending'
                              ? 'bg-warning/15 text-warning'
                              : act.status === 'executed'
                                ? 'bg-success/15 text-success'
                                : act.status === 'rolled_back'
                                  ? 'bg-primary/15 text-blue-100'
                                  : 'bg-error/15 text-error'
                          }`}
                        >
                          {act.status}
                        </span>
                      </div>
                      <span className="font-mono text-xs text-on-card tabular-nums">
                        Proposed by {act.proposed_by_email || 'user'} · Est. {act.estimated_rows ?? '—'} row(s)
                      </span>
                    </div>

                    <pre className="p-3 rounded-lg bg-background border border-white/10 font-mono text-xs text-on-surface overflow-x-auto">
                      {act.query}
                    </pre>

                    {act.decided_by_email && (
                      <div className="text-xs text-on-card">
                        Last decision by <span className="text-white font-mono">{act.decided_by_email}</span>
                      </div>
                    )}

                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      {act.status === 'pending' && (
                        <>
                          <button
                            onClick={() => handleHitlDecision(act.action_id, 'confirm')}
                            disabled={actingId === act.action_id}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-success text-white text-xs font-semibold disabled:opacity-50"
                          >
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            Approve &amp; Execute
                          </button>
                          <button
                            onClick={() => handleHitlDecision(act.action_id, 'reject')}
                            disabled={actingId === act.action_id}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-red-600 hover:bg-error text-white text-xs font-semibold disabled:opacity-50"
                          >
                            <XCircle className="w-3.5 h-3.5" />
                            Reject
                          </button>
                        </>
                      )}
                      {act.status === 'executed' && act.rollback_available && (
                        <button
                          onClick={() => handleHitlDecision(act.action_id, 'rollback')}
                          disabled={actingId === act.action_id}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-surface-high hover:bg-outline border border-white/10 text-white text-xs font-medium disabled:opacity-50"
                        >
                          <Undo2 className="w-3.5 h-3.5" />
                          Rollback Changes
                        </button>
                      )}
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>
        )}

        {/* TAB 2: Team & Invites */}
        {tab === 'team' && isAdmin && (
          <section className="space-y-6">
            <div className="glass-card p-6 space-y-4">
              <h2 className="text-base font-semibold text-white flex items-center gap-2">
                <UserPlus className="w-4 h-4 text-primary" />
                Invite Team Member
              </h2>
              <p className="text-xs text-on-card">
                An invitation is sent directly to your teammate&apos;s email. Whether they are already signed in or sign up later, they will see the invite banner and click Accept &amp; Join.
              </p>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (inviteEmail.trim()) {
                    inviteMutation.mutate({ email: inviteEmail.trim(), role: inviteRole });
                  }
                }}
                className="flex flex-wrap sm:flex-nowrap gap-2"
              >
                <div className="relative flex-1 min-w-[220px]">
                  <Mail className="w-4 h-4 text-on-card absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="email"
                    required
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    placeholder="teammate@company.com"
                    className="w-full bg-surface border border-white/10 rounded-lg pl-9 pr-3 py-2 text-sm text-white placeholder:text-on-card focus:border-primary focus:outline-none"
                  />
                </div>
                <select
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value)}
                  className="bg-surface border border-white/10 text-white rounded-lg px-3 py-2 text-xs focus:border-primary focus:outline-none"
                >
                  <option value="analyst">Analyst (Propose &amp; Query)</option>
                  <option value="viewer">Viewer (Read-Only)</option>
                  <option value="admin">Admin (Full Control &amp; Approve)</option>
                </select>
                <button
                  type="submit"
                  disabled={!inviteEmail.trim() || inviteMutation.isPending}
                  className="px-4 py-2 rounded-lg bg-primary-hover hover:bg-primary text-white text-xs font-semibold disabled:opacity-50"
                >
                  {inviteMutation.isPending ? 'Inviting...' : 'Send Invite'}
                </button>
              </form>
            </div>

            <div className="glass-card p-6 space-y-4">
              <h2 className="text-base font-semibold text-white">Active Members ({members.length})</h2>
              <div className="divide-y divide-white/10">
                {members.map((m) => (
                  <div key={m.user_id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="text-sm font-medium text-white flex items-center gap-2">
                        <span>{m.full_name}</span>
                        {!m.is_active && (
                          <span className="px-2 py-0.5 rounded bg-error/15 text-error text-[10px] uppercase">
                            Disabled
                          </span>
                        )}
                      </div>
                      <div className="font-mono text-xs text-on-card">{m.email}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <select
                        value={m.role}
                        onChange={(e) => roleMutation.mutate({ userId: m.user_id, role: e.target.value })}
                        disabled={roleMutation.isPending}
                        className="bg-surface border border-white/10 text-white rounded-lg px-2.5 py-1.5 text-xs focus:border-primary focus:outline-none"
                      >
                        <option value="admin">admin</option>
                        <option value="analyst">analyst</option>
                        <option value="viewer">viewer</option>
                      </select>
                      <button
                        onClick={() => removeMemberMutation.mutate(m.user_id)}
                        disabled={removeMemberMutation.isPending}
                        className="p-1.5 rounded-lg text-on-card hover:text-error hover:bg-error/10 transition-colors"
                        title="Remove from workspace"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {pendingInvites.length > 0 && (
              <div className="glass-card p-6 space-y-3">
                <h2 className="text-base font-semibold text-white">Pending Invitations ({pendingInvites.length})</h2>
                <div className="divide-y divide-white/10">
                  {pendingInvites.map((inv) => (
                    <div key={inv.id} className="py-2.5 flex items-center justify-between gap-3">
                      <div>
                        <div className="font-mono text-xs text-white">{inv.email}</div>
                        <div className="text-[11px] text-on-card">
                          Role: <span className="text-primary font-mono">{inv.role}</span> · Waiting for recipient acceptance
                        </div>
                      </div>
                      <button
                        onClick={() => revokeInviteMutation.mutate(inv.id)}
                        className="px-2.5 py-1 rounded-lg bg-error/15 hover:bg-error/25 text-error text-xs font-medium"
                      >
                        Revoke
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>
        )}

        {/* TAB 3: Workspace Audit Log */}
        {tab === 'audit' && isAdmin && (
          <section className="space-y-4">
            <div className="relative max-w-sm">
              <Search className="w-4 h-4 text-on-card absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={auditSearch}
                onChange={(e) => setAuditSearch(e.target.value)}
                placeholder="Filter by action (e.g. hitl, connection, login)..."
                className="w-full bg-surface border border-white/10 rounded-lg pl-9 pr-3 py-2 text-xs text-white placeholder:text-on-card focus:border-primary focus:outline-none"
              />
            </div>

            <div className="glass-card overflow-hidden">
              {loadingAudit ? (
                <div className="p-8 text-center text-xs text-on-card">Loading audit logs...</div>
              ) : auditLogs.length === 0 ? (
                <div className="p-8 text-center text-xs text-on-card">No audit events recorded yet.</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead className="bg-surface border-b border-white/10 text-on-card">
                      <tr>
                        <th className="px-4 py-2.5 font-medium">Timestamp</th>
                        <th className="px-4 py-2.5 font-medium">Actor</th>
                        <th className="px-4 py-2.5 font-medium">Action</th>
                        <th className="px-4 py-2.5 font-medium">Target</th>
                        <th className="px-4 py-2.5 font-medium">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/5 font-mono">
                      {auditLogs.map((log) => (
                        <tr key={log.id} className="hover:bg-white/[0.03]">
                          <td className="px-4 py-2.5 text-on-card whitespace-nowrap tabular-nums">
                            {log.created_at ? new Date(log.created_at).toLocaleString() : '—'}
                          </td>
                          <td className="px-4 py-2.5 text-white">
                            {log.user_email || log.user_id}{' '}
                            <span className="text-on-card">({log.user_role})</span>
                          </td>
                          <td className="px-4 py-2.5 text-primary">{log.action}</td>
                          <td className="px-4 py-2.5 text-on-surface">
                            {log.resource_type ? `${log.resource_type}:${log.resource_id || ''}` : '—'}
                          </td>
                          <td className="px-4 py-2.5">
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] uppercase ${
                                log.status === 'success'
                                  ? 'bg-success/15 text-success'
                                  : 'bg-error/15 text-error'
                              }`}
                            >
                              {log.status}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </section>
        )}

        {/* TAB 4: Platform Super-Admin (Monitor-Only) */}
        {tab === 'platform' && isSuper && (
          <section className="space-y-6">
            <div className="flex items-center justify-between">
              <p className="text-xs text-on-card">
                Read-only cross-platform monitoring dashboard for <span className="font-mono text-white">{currentUser?.email}</span>.
              </p>
              <span className="px-2.5 py-1 rounded-full bg-accent/15 border border-accent/30 font-mono text-[11px] text-purple-200 uppercase">
                Monitor-Only
              </span>
            </div>

            {platformOverview?.metrics && (
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
                {[
                  { label: 'Total Users', val: platformOverview.metrics.total_users },
                  { label: 'Active Users', val: platformOverview.metrics.active_users },
                  { label: 'Workspaces', val: platformOverview.metrics.total_workspaces },
                  { label: 'Connections', val: platformOverview.metrics.total_connections },
                  { label: 'Pending HITL', val: platformOverview.metrics.pending_writes },
                  { label: 'Audit Events', val: platformOverview.metrics.total_audit_events },
                ].map((m) => (
                  <div key={m.label} className="glass-card p-4 space-y-1">
                    <div className="text-[11px] text-on-card">{m.label}</div>
                    <div className="font-mono text-2xl font-semibold text-white tabular-nums">{m.val}</div>
                  </div>
                ))}
              </div>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div className="glass-card p-6 space-y-4">
                <h2 className="text-base font-semibold text-white">Platform Users (Read-Only)</h2>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead className="bg-surface border-b border-white/10 text-on-card">
                      <tr>
                        <th className="px-3 py-2 font-medium">User</th>
                        <th className="px-3 py-2 font-medium">Workspaces</th>
                        <th className="px-3 py-2 font-medium">Status</th>
                        <th className="px-3 py-2 font-medium">Super-Admin</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/5">
                      {(platformUsers?.users || []).map((u) => (
                        <tr key={u.id}>
                          <td className="px-3 py-2.5">
                            <div className="text-white font-medium">{u.full_name}</div>
                            <div className="font-mono text-on-card">{u.email}</div>
                          </td>
                          <td className="px-3 py-2.5 font-mono text-on-surface tabular-nums">
                            {u.workspace_count}
                          </td>
                          <td className="px-3 py-2.5">
                            <span
                              className={`px-2 py-0.5 rounded-full font-mono text-[10px] uppercase ${
                                u.is_active ? 'bg-success/15 text-success' : 'bg-error/15 text-error'
                              }`}
                            >
                              {u.is_active ? 'active' : 'disabled'}
                            </span>
                          </td>
                          <td className="px-3 py-2.5 font-mono text-purple-200">
                            {u.is_superuser ? 'Yes' : 'No'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="glass-card p-6 space-y-4">
                <h2 className="text-base font-semibold text-white">All Workspaces (Read-Only)</h2>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead className="bg-surface border-b border-white/10 text-on-card">
                      <tr>
                        <th className="px-3 py-2 font-medium">Workspace</th>
                        <th className="px-3 py-2 font-medium">Members</th>
                        <th className="px-3 py-2 font-medium">Connections</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/5">
                      {(platformOverview?.workspaces || []).map((ws) => (
                        <tr key={ws.id}>
                          <td className="px-3 py-2.5">
                            <div className="text-white font-medium">{ws.name}</div>
                            <div className="font-mono text-[11px] text-on-card">{ws.id}</div>
                          </td>
                          <td className="px-3 py-2.5 font-mono text-on-surface tabular-nums">
                            {ws.member_count}
                          </td>
                          <td className="px-3 py-2.5 font-mono text-on-surface tabular-nums">
                            {ws.connection_count}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            {globalAudit?.logs?.length > 0 && (
              <div className="glass-card p-6 space-y-3">
                <h2 className="text-base font-semibold text-white">Cross-Workspace Audit Stream</h2>
                <div className="space-y-2 max-h-72 overflow-y-auto font-mono text-xs">
                  {globalAudit.logs.slice(0, 50).map((log) => (
                    <div
                      key={log.id}
                      className="p-2.5 rounded bg-surface border border-white/10 flex flex-wrap justify-between gap-2"
                    >
                      <span>
                        <span className="text-primary">{log.action}</span> ·{' '}
                        <span className="text-white">{log.user_email || log.user_id}</span> ·{' '}
                        <span className="text-on-card">ws:{log.tenant_id}</span>
                      </span>
                      <span className="text-on-card tabular-nums">
                        {log.created_at ? new Date(log.created_at).toLocaleString() : ''}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>
        )}
      </div>
    </div>
  );
}
