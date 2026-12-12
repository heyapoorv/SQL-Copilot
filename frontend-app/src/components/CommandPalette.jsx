import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Search,
  MessageSquare,
  BarChart2,
  Database,
  History,
  Network,
  Settings,
  ShieldCheck,
  RotateCcw,
  ArrowRight,
} from 'lucide-react';
import { connectionService } from '../services/connectionService';
import { useAppStore } from '../store/useAppStore';

const NAV_ACTIONS = [
  { id: 'nav-chat', label: 'Go to AI Chat', path: '/app', icon: MessageSquare, category: 'Navigation' },
  { id: 'nav-dash', label: 'Go to Dashboard', path: '/dashboard', icon: BarChart2, category: 'Navigation' },
  { id: 'nav-db', label: 'Go to Database Explorer', path: '/database', icon: Database, category: 'Navigation' },
  { id: 'nav-hist', label: 'Go to Query History', path: '/history', icon: History, category: 'Navigation' },
  { id: 'nav-wf', label: 'Go to AI Workflow Monitor', path: '/workflow', icon: Network, category: 'Navigation' },
  { id: 'nav-set', label: 'Go to Settings & Connections', path: '/settings', icon: Settings, category: 'Navigation' },
];

export default function CommandPalette({ open, onClose }) {
  const [query, setQuery] = useState('');
  const navigate = useNavigate();
  const { activeConnection, setActiveConnection, clearConversation, currentUser } = useAppStore();
  const isAdminOrSuper = currentUser?.role === 'admin' || currentUser?.is_superuser;

  const { data: connData } = useQuery({
    queryKey: ['connections'],
    queryFn: connectionService.listConnections,
    enabled: open,
  });

  useEffect(() => {
    if (!open) setQuery('');
  }, [open]);

  if (!open) return null;

  const q = query.trim().toLowerCase();
  const connections = (connData?.connections || []).map((c) => ({
    id: `conn-${c.id}`,
    label: `Switch DB: ${c.name} (${c.dialect})`,
    connId: c.id,
    isActive: c.id === activeConnection,
    icon: Database,
    category: 'Connections',
  }));

  const quickActions = [
    {
      id: 'act-new-chat',
      label: 'Start New Chat Session',
      action: () => {
        clearConversation();
        navigate('/app');
      },
      icon: RotateCcw,
      category: 'Actions',
    },
  ];

  const adminActions = isAdminOrSuper
    ? [
        {
          id: 'nav-admin',
          label: 'Go to Admin & Audit',
          path: '/admin',
          icon: ShieldCheck,
          category: 'Navigation',
        },
      ]
    : [];

  const allItems = [...quickActions, ...NAV_ACTIONS, ...adminActions, ...connections].filter(
    (item) => !q || item.label.toLowerCase().includes(q) || item.category.toLowerCase().includes(q)
  );

  const handleSelect = (item) => {
    if (item.path) {
      navigate(item.path);
    } else if (item.connId) {
      setActiveConnection(item.connId);
    } else if (item.action) {
      item.action();
    }
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/65 backdrop-blur-sm flex items-start justify-center pt-[14vh] p-4"
      onClick={onClose}
    >
      <div
        className="glass-card max-w-lg w-full border-white/15 shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-3 px-4 py-3 border-b border-white/10">
          <Search className="w-4 h-4 text-primary shrink-0" />
          <input
            autoFocus
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') onClose();
              if (e.key === 'Enter' && allItems[0]) handleSelect(allItems[0]);
            }}
            placeholder="Jump to page, switch database, or run action..."
            className="flex-1 bg-transparent text-sm text-white placeholder:text-on-card focus:outline-none"
          />
          <kbd className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-white/10 text-on-card">ESC</kbd>
        </div>

        <div className="max-h-80 overflow-y-auto p-2 space-y-1">
          {allItems.length === 0 ? (
            <div className="py-8 text-center text-xs text-on-card">No matching commands.</div>
          ) : (
            allItems.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  onClick={() => handleSelect(item)}
                  className="w-full flex items-center justify-between px-3 py-2.5 rounded-lg text-left hover:bg-white/[0.06] text-sm text-on-surface hover:text-white transition-colors group"
                >
                  <span className="flex items-center gap-2.5 min-w-0">
                    <Icon className="w-4 h-4 text-primary shrink-0" />
                    <span className="truncate">{item.label}</span>
                    {item.isActive && (
                      <span className="px-1.5 py-0.5 text-[10px] rounded bg-success/20 text-success">
                        Active
                      </span>
                    )}
                  </span>
                  <span className="flex items-center gap-2 text-[11px] text-on-card shrink-0">
                    {item.category}
                    <ArrowRight className="w-3.5 h-3.5 opacity-0 group-hover:opacity-100 transition-opacity" />
                  </span>
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
