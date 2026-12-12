import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Settings as SettingsIcon,
  Save,
  Database,
  Shield,
  Trash2,
  KeyRound,
  Plus,
  Check,
  Upload,
  BookOpen,
  Layers,
  Users,
} from 'lucide-react';
import { toast } from 'react-hot-toast';
import { useAppStore } from '../store/useAppStore';
import { connectionService } from '../services/connectionService';
import { rulesService } from '../services/rulesService';
import { workspaceService } from '../services/workspaceService';

export default function Settings() {
  const {
    settings,
    updateSettings,
    activeConnection,
    setActiveConnection,
    authToken,
    setAuthToken,
    currentUser,
    setAuthSession,
    setWorkspaces,
    clearConversation,
  } = useAppStore();
  const queryClient = useQueryClient();
  const uploadInputRef = useRef(null);

  const [localSettings, setLocalSettings] = useState(settings);
  const [tokenInput, setTokenInput] = useState(authToken);
  const [connName, setConnName] = useState('');
  const [connUrl, setConnUrl] = useState('');
  const [connReadOnly, setConnReadOnly] = useState(true);
  const [ruleTitle, setRuleTitle] = useState('');
  const [ruleText, setRuleText] = useState('');
  const [newWsName, setNewWsName] = useState('');
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState('analyst');

  const activeWsId = currentUser?.tenant_id || 'default';

  const { data: wsData } = useQuery({
    queryKey: ['workspaces', activeWsId],
    queryFn: workspaceService.listWorkspaces,
  });

  const { data: membersData } = useQuery({
    queryKey: ['workspaceMembers', activeWsId],
    queryFn: () => workspaceService.listMembers(activeWsId),
    enabled: Boolean(currentUser),
  });

  const switchWsMutation = useMutation({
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
      toast.success(`Workspace "${res.workspace.name}" created.`);
      if (res.workspace?.id) {
        switchWsMutation.mutate(res.workspace.id);
      }
    },
  });

  const inviteMemberMutation = useMutation({
    mutationFn: (payload) => workspaceService.inviteMember(activeWsId, payload),
    onSuccess: (res) => {
      setInviteEmail('');
      if (res.status === 'updated_member') {
        toast.success(`Updated ${res.member.email} to ${res.member.role}.`);
      } else {
        toast.success(`Invitation sent to ${res.invite?.email || 'teammate'}. They can accept once signed in.`);
      }
      queryClient.invalidateQueries({ queryKey: ['workspaceMembers', activeWsId] });
      queryClient.invalidateQueries({ queryKey: ['myInvites'] });
    },
  });

  const updateMemberRoleMutation = useMutation({
    mutationFn: ({ userId, role }) => workspaceService.updateMemberRole(activeWsId, userId, { role }),
    onSuccess: (res) => {
      toast.success(`Updated member role to ${res.role}.`);
      queryClient.invalidateQueries({ queryKey: ['workspaceMembers', activeWsId] });
    },
  });

  const removeMemberMutation = useMutation({
    mutationFn: (userId) => workspaceService.removeMember(activeWsId, userId),
    onSuccess: () => {
      toast.success('Member removed.');
      queryClient.invalidateQueries({ queryKey: ['workspaceMembers', activeWsId] });
    },
  });

  const revokeInviteMutation = useMutation({
    mutationFn: (inviteId) => workspaceService.revokeInvite(activeWsId, inviteId),
    onSuccess: () => {
      toast.success('Pending invite revoked.');
      queryClient.invalidateQueries({ queryKey: ['workspaceMembers', activeWsId] });
    },
  });

  const { data: connData } = useQuery({
    queryKey: ['connections'],
    queryFn: connectionService.listConnections,
  });

  const { data: rulesData } = useQuery({
    queryKey: ['businessRules', activeConnection],
    queryFn: () => rulesService.listRules(activeConnection),
  });

  const testConnMutation = useMutation({
    mutationFn: connectionService.testConnection,
    onSuccess: (res) => {
      if (res?.ok) {
        toast.success(`Connection OK (${res.dialect})`);
      } else {
        toast.error(res?.error || 'Connection test failed.');
      }
    },
  });

  const createConnMutation = useMutation({
    mutationFn: connectionService.createConnection,
    onSuccess: (res) => {
      toast.success(`Added connection "${res.connection.name}"`);
      setConnName('');
      setConnUrl('');
      queryClient.invalidateQueries({ queryKey: ['connections'] });
    },
  });

  const uploadDatasetMutation = useMutation({
    mutationFn: (file) => connectionService.uploadDataset(file),
    onSuccess: (res) => {
      setActiveConnection(res.connection.id);
      queryClient.invalidateQueries({ queryKey: ['connections'] });
      toast.success(`Uploaded "${res.table_name}" (${res.row_count} rows) as DuckDB!`);
    },
  });

  const deleteConnMutation = useMutation({
    mutationFn: connectionService.deleteConnection,
    onSuccess: (res) => {
      if (activeConnection === res.deleted_id) {
        setActiveConnection('default');
      }
      toast.success('Connection removed.');
      queryClient.invalidateQueries({ queryKey: ['connections'] });
    },
  });

  const toggleReadOnlyMutation = useMutation({
    mutationFn: ({ id, read_only }) => connectionService.updateConnection(id, { read_only }),
    onSuccess: (res) => {
      toast.success(
        res.connection.read_only
          ? `"${res.connection.name}" set to Read-Only`
          : `"${res.connection.name}" enabled for HITL Writes`
      );
      queryClient.invalidateQueries({ queryKey: ['connections'] });
    },
  });

  const createRuleMutation = useMutation({
    mutationFn: rulesService.createRule,
    onSuccess: () => {
      setRuleTitle('');
      setRuleText('');
      toast.success('Business rule added.');
      queryClient.invalidateQueries({ queryKey: ['businessRules', activeConnection] });
    },
  });

  const deleteRuleMutation = useMutation({
    mutationFn: rulesService.deleteRule,
    onSuccess: () => {
      toast.success('Rule deleted.');
      queryClient.invalidateQueries({ queryKey: ['businessRules', activeConnection] });
    },
  });

  const handleSave = () => {
    updateSettings(localSettings);
    setAuthToken(tokenInput.trim());
    toast.success('Settings saved.');
  };

  const connections = connData?.connections || [];
  const rules = rulesData?.rules || [];
  const workspaces = wsData?.workspaces || [];
  const members = membersData?.members || [];
  const pendingInvites = membersData?.pending_invites || [];
  const userRole = currentUser?.role || 'admin';
  const isAdmin = userRole === 'admin';
  const canAnalyze = userRole !== 'viewer';

  return (
    <div className="p-8 h-full overflow-y-auto bg-background">
      <div className="max-w-3xl mx-auto space-y-6">
        <div className="mb-2">
          <div className="flex items-center gap-3">
            <SettingsIcon className="w-7 h-7 text-primary" />
            <h1 className="text-2xl font-semibold text-white tracking-tight">Workspace Settings</h1>
          </div>
          <p className="text-sm text-on-card mt-1">
            Manage team access, database connections, domain glossary rules, and AST guardrails.
          </p>
        </div>

        {/* Workspace & Team Management */}
        <div className="glass-card p-6 space-y-4">
          <h2 className="text-xl font-bold text-white flex items-center gap-2">
            <Layers className="w-5 h-5 text-accent" />
            Workspaces & Team
          </h2>

          <div className="space-y-2">
            {workspaces.map((ws) => (
              <div
                key={ws.id}
                className={`flex items-center justify-between p-3 rounded-xl border ${
                  ws.is_active ? 'bg-primary/10 border-primary/40' : 'bg-white/5 border-white/10'
                }`}
              >
                <div>
                  <div className="text-sm font-semibold text-white flex items-center gap-2">
                    {ws.name}
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-white/10 text-primary uppercase">
                      {ws.role}
                    </span>
                  </div>
                  <div className="text-xs text-on-card">{ws.member_count} member(s)</div>
                </div>
                <button
                  onClick={() => switchWsMutation.mutate(ws.id)}
                  disabled={ws.is_active || switchWsMutation.isPending}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium ${
                    ws.is_active
                      ? 'bg-primary text-white'
                      : 'bg-white/10 text-on-card hover:text-white'
                  }`}
                >
                  {ws.is_active ? 'Active' : 'Switch'}
                </button>
              </div>
            ))}
          </div>

          <div className="flex gap-2 pt-2 border-t border-white/10">
            <input
              type="text"
              value={newWsName}
              onChange={(e) => setNewWsName(e.target.value)}
              placeholder="New workspace name (e.g. Finance Team)"
              className="flex-1 bg-surface border border-white/10 text-white rounded-lg px-3 py-2 text-sm focus:border-primary focus:outline-none"
            />
            <button
              onClick={() => createWsMutation.mutate({ name: newWsName.trim() })}
              disabled={!newWsName.trim() || createWsMutation.isPending}
              className="px-4 py-2 rounded-lg bg-primary hover:bg-primary-hover text-xs font-semibold text-white inline-flex items-center gap-1 disabled:opacity-50"
            >
              <Plus className="w-3.5 h-3.5" />
              Create Workspace
            </button>
          </div>

          {members.length > 0 && (
            <div className="pt-3 border-t border-white/10 space-y-3">
              <div className="text-xs font-semibold uppercase text-on-card flex items-center gap-1.5">
                <Users className="w-3.5 h-3.5" />
                Workspace Members ({members.length})
              </div>
              <div className="space-y-1.5">
                {members.map((m) => (
                  <div
                    key={m.user_id}
                    className="flex items-center justify-between text-xs px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.06] gap-2"
                  >
                    <span className="text-white truncate">
                      {m.full_name} <span className="text-on-card">({m.email})</span>
                    </span>
                    <div className="flex items-center gap-2 shrink-0">
                      {isAdmin ? (
                        <>
                          <select
                            value={m.role}
                            onChange={(e) =>
                              updateMemberRoleMutation.mutate({ userId: m.user_id, role: e.target.value })
                            }
                            disabled={updateMemberRoleMutation.isPending}
                            className="bg-surface border border-white/10 text-white rounded px-2 py-0.5 text-[11px]"
                          >
                            <option value="admin">admin</option>
                            <option value="analyst">analyst</option>
                            <option value="viewer">viewer</option>
                          </select>
                          <button
                            onClick={() => removeMemberMutation.mutate(m.user_id)}
                            disabled={removeMemberMutation.isPending}
                            className="p-1 rounded text-on-card hover:text-error hover:bg-error/10"
                            title="Remove member"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </>
                      ) : (
                        <span className="px-2 py-0.5 rounded bg-white/10 text-primary uppercase font-semibold">
                          {m.role}
                        </span>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              {pendingInvites.length > 0 && (
                <div className="space-y-1.5 pt-2">
                  <div className="text-[11px] font-semibold uppercase text-warning">
                    Pending Invitations (awaiting signup)
                  </div>
                  {pendingInvites.map((inv) => (
                    <div
                      key={inv.id}
                      className="flex items-center justify-between text-xs px-3 py-1.5 rounded-lg bg-warning/10 border border-warning/25"
                    >
                      <span className="text-white font-mono">
                        {inv.email} <span className="text-warning">({inv.role})</span>
                      </span>
                      {isAdmin && (
                        <button
                          onClick={() => revokeInviteMutation.mutate(inv.id)}
                          className="text-[11px] text-error hover:underline"
                        >
                          Revoke
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {isAdmin ? (
                <div className="flex gap-2">
                  <input
                    type="email"
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    placeholder="Invite teammate by email (works before or after signup)..."
                    className="flex-1 bg-surface border border-white/10 text-white rounded-lg px-3 py-2 text-xs focus:border-primary focus:outline-none"
                  />
                  <select
                    value={inviteRole}
                    onChange={(e) => setInviteRole(e.target.value)}
                    className="bg-surface border border-white/10 text-white rounded-lg px-2.5 py-2 text-xs focus:border-primary focus:outline-none"
                  >
                    <option value="analyst">Analyst</option>
                    <option value="viewer">Viewer</option>
                    <option value="admin">Admin</option>
                  </select>
                  <button
                    onClick={() =>
                      inviteMemberMutation.mutate({ email: inviteEmail.trim(), role: inviteRole })
                    }
                    disabled={!inviteEmail.trim() || inviteMemberMutation.isPending}
                    className="px-3 py-2 rounded-lg bg-accent text-white text-xs font-semibold disabled:opacity-50"
                  >
                    Invite
                  </button>
                </div>
              ) : (
                <p className="text-[11px] text-on-card">
                  Only workspace Admins can invite members or modify roles.
                </p>
              )}
            </div>
          )}
        </div>

        {/* Database Connections */}
        <div className="glass-card p-6 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-xl font-bold text-white flex items-center gap-2">
              <Database className="w-5 h-5 text-primary" />
              Database Connections
            </h2>
            {canAnalyze && (
              <div>
                <input
                  ref={uploadInputRef}
                  type="file"
                  accept=".csv,.xlsx,.xls,.parquet"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) uploadDatasetMutation.mutate(file);
                    e.target.value = '';
                  }}
                />
                <button
                  onClick={() => uploadInputRef.current?.click()}
                  disabled={uploadDatasetMutation.isPending}
                  className="px-3 py-1.5 rounded-lg bg-accent/20 hover:bg-accent/30 text-accent text-xs font-semibold inline-flex items-center gap-1.5"
                >
                  <Upload className="w-3.5 h-3.5" />
                  {uploadDatasetMutation.isPending ? 'Uploading...' : 'Upload CSV / Excel / Parquet'}
                </button>
              </div>
            )}
          </div>

          <div className="space-y-2">
            {connections.map((conn) => {
              const isActive = activeConnection === conn.id;
              return (
                <div
                  key={conn.id}
                  className={`flex items-center justify-between p-3 rounded-xl border ${
                    isActive ? 'bg-primary/10 border-primary/40' : 'bg-white/5 border-white/10'
                  }`}
                >
                  <div className="min-w-0 pr-3">
                    <div className="text-sm font-semibold text-white flex items-center gap-2">
                      {conn.name}
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-white/10 text-primary uppercase">
                        {conn.dialect}
                      </span>
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded uppercase ${
                          conn.read_only ? 'bg-white/10 text-on-card' : 'bg-warning/20 text-warning'
                        }`}
                      >
                        {conn.read_only ? 'Read-Only' : 'Write (HITL)'}
                      </span>
                    </div>
                    <div className="text-xs font-mono text-on-card truncate">{conn.masked_url}</div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    {isAdmin && !conn.is_default && (
                      <button
                        onClick={() =>
                          toggleReadOnlyMutation.mutate({ id: conn.id, read_only: !conn.read_only })
                        }
                        className="px-2.5 py-1.5 rounded-lg text-xs bg-white/5 hover:bg-white/10 text-on-card hover:text-white border border-white/10"
                        title="Toggle Read-Only vs HITL Write Mode"
                      >
                        {conn.read_only ? 'Enable Writes' : 'Lock Read-Only'}
                      </button>
                    )}
                    <button
                      onClick={() => setActiveConnection(conn.id)}
                      className={`px-3 py-1.5 rounded-lg text-xs font-medium flex items-center gap-1 ${
                        isActive ? 'bg-primary text-white' : 'bg-white/10 text-on-card hover:text-white'
                      }`}
                    >
                      {isActive && <Check className="w-3.5 h-3.5" />}
                      {isActive ? 'Active' : 'Use'}
                    </button>
                    {isAdmin && !conn.is_default && (
                      <button
                        onClick={() => deleteConnMutation.mutate(conn.id)}
                        className="p-1.5 rounded-lg bg-red-500/20 text-red-400 hover:bg-red-500/30"
                        title="Delete connection"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          {isAdmin ? (
            <div className="pt-3 border-t border-white/10 space-y-3">
              <div className="text-xs font-semibold uppercase text-on-card">
                Add External Database (PostgreSQL, MySQL, MongoDB, DuckDB)
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <input
                  type="text"
                  value={connName}
                  onChange={(e) => setConnName(e.target.value)}
                  placeholder="Name (e.g. Sales Postgres or Orders Mongo)"
                  className="bg-surface border border-white/10 text-white rounded-lg px-3 py-2 text-sm focus:border-primary focus:outline-none"
                />
                <input
                  type="password"
                  value={connUrl}
                  onChange={(e) => setConnUrl(e.target.value)}
                  placeholder="postgresql+asyncpg://... | mysql+aiomysql://... | mongodb://..."
                  className="bg-surface border border-white/10 text-white rounded-lg px-3 py-2 text-sm font-mono focus:border-primary focus:outline-none"
                />
              </div>
              <div className="flex items-center justify-between gap-3">
                <label className="inline-flex items-center gap-2 text-xs text-on-card cursor-pointer">
                  <input
                    type="checkbox"
                    checked={connReadOnly}
                    onChange={(e) => setConnReadOnly(e.target.checked)}
                    className="rounded border-white/20 bg-black/30"
                  />
                  Read-only (uncheck to allow Human-in-the-Loop CRUD writes)
                </label>
                <div className="flex gap-2">
                  <button
                    onClick={() => testConnMutation.mutate(connUrl)}
                    disabled={!connUrl.trim() || testConnMutation.isPending}
                    className="px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 text-xs text-white disabled:opacity-50"
                  >
                    {testConnMutation.isPending ? 'Testing...' : 'Test Connection'}
                  </button>
                  <button
                    onClick={() =>
                      createConnMutation.mutate({
                        name: connName.trim(),
                        connection_url: connUrl.trim(),
                        read_only: connReadOnly,
                      })
                    }
                    disabled={!connName.trim() || !connUrl.trim() || createConnMutation.isPending}
                    className="px-3 py-1.5 rounded-lg bg-primary hover:bg-primary-hover text-xs font-semibold text-white inline-flex items-center gap-1 disabled:opacity-50"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    Save Connection
                  </button>
                </div>
              </div>
            </div>
          ) : (
            <div className="pt-3 border-t border-white/10 text-xs text-on-card">
              Only workspace Admins can add, remove, or enable writes on database connections.
            </div>
          )}
        </div>

        {/* Business Rules / Semantic Glossary */}
        <div className="glass-card p-6 space-y-4">
          <h2 className="text-xl font-bold text-white flex items-center gap-2">
            <BookOpen className="w-5 h-5 text-accent" />
            Business Rules & Glossary ({activeConnection})
          </h2>
          <p className="text-xs text-on-card">
            Define domain rules injected into AI query generation (e.g. &ldquo;Active revenue excludes status = refunded&rdquo;).
          </p>

          <div className="space-y-2">
            {rules.map((r) => (
              <div key={r.id} className="flex items-start justify-between p-3 rounded-xl bg-white/5 border border-white/10 gap-3">
                <div>
                  <div className="text-sm font-semibold text-white">{r.title}</div>
                  <div className="text-xs text-on-card mt-0.5">{r.rule_text}</div>
                </div>
                {canAnalyze && (
                  <button
                    onClick={() => deleteRuleMutation.mutate(r.id)}
                    className="p-1.5 rounded-lg bg-red-500/20 text-red-400 hover:bg-red-500/30 shrink-0"
                    title="Delete rule"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>

          {canAnalyze && (
            <div className="grid grid-cols-1 gap-3 pt-2 border-t border-white/10">
              <input
                type="text"
                value={ruleTitle}
                onChange={(e) => setRuleTitle(e.target.value)}
                placeholder="Rule title (e.g. Net Revenue Definition)"
                className="bg-surface border border-white/10 text-white rounded-lg px-3 py-2 text-sm focus:border-primary focus:outline-none"
              />
              <textarea
                value={ruleText}
                onChange={(e) => setRuleText(e.target.value)}
                rows={2}
                placeholder="Rule instruction (e.g. Always filter WHERE deleted_at IS NULL and status = 'paid')"
                className="bg-surface border border-white/10 text-white rounded-lg px-3 py-2 text-sm focus:border-primary focus:outline-none"
              />
              <div className="flex justify-end">
                <button
                  onClick={() =>
                    createRuleMutation.mutate({
                      connection_id: activeConnection,
                      title: ruleTitle.trim(),
                      rule_text: ruleText.trim(),
                    })
                  }
                  disabled={!ruleTitle.trim() || !ruleText.trim() || createRuleMutation.isPending}
                  className="px-3 py-1.5 rounded-lg bg-accent hover:opacity-90 text-xs font-semibold text-white inline-flex items-center gap-1 disabled:opacity-50"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Add Rule
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Copilot Preferences */}
        <div className="glass-card p-6 space-y-5">
          <h2 className="text-xl font-bold text-white flex items-center gap-2">
            <Shield className="w-5 h-5 text-success" />
            Copilot & Security Preferences
          </h2>

          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-white font-medium">Default Dialect Fallback</h3>
              <p className="text-sm text-on-card">Used when the active connection does not specify one</p>
            </div>
            <select
              value={localSettings.dialect}
              onChange={(e) => setLocalSettings((p) => ({ ...p, dialect: e.target.value }))}
              className="bg-surface border border-white/10 text-white rounded-lg px-4 py-2 focus:border-primary focus:outline-none"
            >
              <option value="postgresql">PostgreSQL</option>
              <option value="mysql">MySQL</option>
              <option value="duckdb">DuckDB</option>
              <option value="mongodb">MongoDB</option>
              <option value="sqlite">SQLite</option>
            </select>
          </div>

          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-white font-medium">Auto-Visualize Data</h3>
              <p className="text-sm text-on-card">Generate charts automatically for aggregate results</p>
            </div>
            <label className="relative inline-flex items-center cursor-pointer">
              <input
                type="checkbox"
                className="sr-only peer"
                checked={localSettings.autoVisualize}
                onChange={(e) => setLocalSettings((p) => ({ ...p, autoVisualize: e.target.checked }))}
              />
              <div className="w-11 h-6 bg-white/10 rounded-full peer peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-primary" />
            </label>
          </div>

          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-white font-medium">Strict Validation Mode</h3>
              <p className="text-sm text-on-card">Verify tables/collections and fields against live schema</p>
            </div>
            <label className="relative inline-flex items-center cursor-pointer">
              <input
                type="checkbox"
                className="sr-only peer"
                checked={localSettings.strictMode}
                onChange={(e) => setLocalSettings((p) => ({ ...p, strictMode: e.target.checked }))}
              />
              <div className="w-11 h-6 bg-white/10 rounded-full peer peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-success" />
            </label>
          </div>

          <div className="pt-2 border-t border-white/10 space-y-2">
            <label className="text-sm font-medium text-white flex items-center gap-2">
              <KeyRound className="w-4 h-4 text-accent" />
              API Bearer Token (Optional Override)
            </label>
            <input
              type="password"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              placeholder="Populated automatically on Sign In, or paste static service token"
              className="w-full bg-surface border border-white/10 text-white rounded-lg px-3 py-2 text-sm font-mono focus:border-primary focus:outline-none"
            />
          </div>
        </div>

        {/* Data Management */}
        <div className="glass-card p-6 space-y-4">
          <h2 className="text-xl font-bold text-white flex items-center gap-2">
            <Trash2 className="w-5 h-5 text-red-500" />
            Data Management
          </h2>
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-white font-medium">Clear Active Conversation</h3>
              <p className="text-sm text-on-card">Reset current chat messages and draft query</p>
            </div>
            <button
              onClick={() => {
                clearConversation();
                toast.success('Conversation cleared.');
              }}
              className="px-4 py-2 bg-red-500/20 hover:bg-red-500/30 text-red-400 font-medium rounded-lg border border-red-500/30"
            >
              Clear Chat
            </button>
          </div>
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-white font-medium">Clear Query Cache</h3>
              <p className="text-sm text-on-card">Force fresh fetches from the backend</p>
            </div>
            <button
              onClick={() => {
                queryClient.clear();
                toast.success('Application cache cleared.');
              }}
              className="px-4 py-2 bg-white/5 hover:bg-white/10 text-white font-medium rounded-lg border border-white/10"
            >
              Clear Cache
            </button>
          </div>
        </div>

        <div className="flex justify-end pt-2">
          <button
            onClick={handleSave}
            className="px-6 py-3 bg-primary hover:bg-primary-hover text-white font-bold rounded-xl flex items-center gap-2 transition-colors"
          >
            <Save className="w-5 h-5" />
            Save Preferences
          </button>
        </div>
      </div>
    </div>
  );
}
