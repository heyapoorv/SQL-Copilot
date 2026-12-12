import { useQuery } from '@tanstack/react-query';
import { Database, Layers, Search } from 'lucide-react';
import { healthService } from '../services/healthService';
import { workspaceService } from '../services/workspaceService';
import { connectionService } from '../services/connectionService';
import { useAppStore } from '../store/useAppStore';

export default function Navbar({ onOpenPalette }) {
  const { activeConnection, setActiveConnection, currentUser } = useAppStore();

  const { data: health } = useQuery({
    queryKey: ['systemHealth'],
    queryFn: healthService.checkHealth,
    refetchInterval: 30000,
    retry: 1,
  });

  const { data: wsData } = useQuery({
    queryKey: ['workspaces', currentUser?.tenant_id],
    queryFn: workspaceService.listWorkspaces,
  });

  const { data: connData } = useQuery({
    queryKey: ['connections', currentUser?.tenant_id],
    queryFn: connectionService.listConnections,
  });

  const activeWs = (wsData?.workspaces || []).find((w) => w.is_active);
  const connections = connData?.connections || [];
  const dbOk = health?.database_connected;

  return (
    <header className="h-16 bg-surface/90 backdrop-blur-md border-b border-white/10 flex items-center justify-between px-6 flex-shrink-0 z-10 gap-4">
      <div className="flex items-center gap-2.5 text-sm text-on-surface min-w-0">
        {activeWs && (
          <div className="hidden sm:inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-card border border-white/10 shrink-0">
            <Layers className="w-3.5 h-3.5 text-primary" />
            <span className="text-xs font-medium text-white truncate max-w-[150px]">
              {activeWs.name}
            </span>
          </div>
        )}

        <div className="inline-flex items-center gap-1.5 bg-card border border-white/10 rounded-full px-3 py-1">
          <Database className="w-3.5 h-3.5 text-on-card shrink-0" />
          <select
            value={activeConnection}
            onChange={(e) => setActiveConnection(e.target.value)}
            aria-label="Active Database Connection"
            className="bg-transparent font-mono text-xs text-on-surface focus:outline-none cursor-pointer pr-1"
          >
            {connections.length === 0 ? (
              <option value={activeConnection} className="bg-surface text-white">
                {activeConnection}
              </option>
            ) : (
              connections.map((c) => (
                <option key={c.id} value={c.id} className="bg-surface text-white">
                  {c.name} · {c.dialect} {c.read_only ? '' : '· Write'}
                </option>
              ))
            )}
          </select>
        </div>
      </div>

      <div className="flex items-center gap-2.5 shrink-0">
        {onOpenPalette && (
          <button
            onClick={onOpenPalette}
            className="hidden md:inline-flex items-center gap-2 px-3 py-1 rounded-full bg-card hover:bg-surface-high border border-white/10 text-xs text-on-card hover:text-white transition-colors"
            title="Quick Navigation (Ctrl+K)"
          >
            <Search className="w-3.5 h-3.5" />
            <span>Quick Jump</span>
            <kbd className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-background/60 border border-white/10">
              ⌘K
            </kbd>
          </button>
        )}

        <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-success/15 border border-success/30 cursor-default">
          <span
            className={`w-1.5 h-1.5 rounded-full ${
              dbOk === true
                ? 'bg-success shadow-[0_0_6px_#10B981]'
                : dbOk === false
                  ? 'bg-error'
                  : 'bg-warning'
            }`}
          />
          <span
            className={`text-[11px] font-semibold ${
              dbOk === true ? 'text-success' : dbOk === false ? 'text-error' : 'text-warning'
            }`}
          >
            {dbOk === true ? 'DB Online' : dbOk === false ? 'DB Offline' : 'Checking DB'}
          </span>
        </div>
      </div>
    </header>
  );
}
