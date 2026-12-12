import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { History, MessageSquare, Trash2, Play, Search, Clock } from 'lucide-react';
import { toast } from 'react-hot-toast';
import { historyService } from '../services/historyService';
import { useAppStore } from '../store/useAppStore';

export default function QueryHistory() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { loadSession, currentUser } = useAppStore();
  const canAnalyze = (currentUser?.role || 'admin') !== 'viewer';
  const [search, setSearch] = useState('');

  const { data: historyData, isLoading, isError, error } = useQuery({
    queryKey: ['queryHistory'],
    queryFn: historyService.getAllHistory,
  });

  const deleteMutation = useMutation({
    mutationFn: historyService.deleteConversation,
    onSuccess: () => {
      toast.success('Session deleted.');
      queryClient.invalidateQueries({ queryKey: ['queryHistory'] });
    },
  });

  const resumeMutation = useMutation({
    mutationFn: historyService.getConversationHistory,
    onSuccess: (res) => {
      const turns = res?.history || [];
      const hydratedMessages = [];
      let lastSql = '';
      for (const t of turns) {
        if (t.question) hydratedMessages.push({ role: 'user', content: t.question });
        if (t.answer) hydratedMessages.push({ role: 'assistant', content: t.answer, sql: t.sql || '' });
        if (t.sql) lastSql = t.sql;
      }
      loadSession({
        conversationId: res.conversation_id,
        messages: hydratedMessages,
        currentSQL: lastSql,
      });
      navigate('/app');
    },
  });

  const q = search.trim().toLowerCase();
  const sessions = (historyData?.sessions || []).filter((s) => {
    if (!q) return true;
    return (
      (s.session_id || '').toLowerCase().includes(q) ||
      (s.first_query || '').toLowerCase().includes(q) ||
      (s.last_query || '').toLowerCase().includes(q) ||
      (s.last_sql || '').toLowerCase().includes(q)
    );
  });

  if (isLoading) {
    return (
      <div className="p-8 h-full bg-background flex flex-col space-y-6 animate-pulse">
        <div className="h-10 bg-white/5 w-1/4 rounded-lg" />
        {[...Array(3)].map((_, i) => (
          <div key={i} className="glass-card p-6 h-40 bg-white/5" />
        ))}
      </div>
    );
  }

  if (isError) {
    return (
      <div className="p-8 h-full bg-background flex items-center justify-center text-red-500">
        Failed to load history: {error.message}
      </div>
    );
  }

  return (
    <div className="p-6 lg:p-8 h-full overflow-y-auto bg-background">
      <div className="max-w-5xl mx-auto space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <History className="w-7 h-7 text-primary shrink-0" />
            <div>
              <h1 className="text-2xl font-semibold text-white tracking-tight">Query History</h1>
              <p className="text-sm text-on-card mt-0.5">
                Resume prior conversational sessions or inspect generated SQL and MQL statements.
              </p>
            </div>
          </div>

          <div className="relative w-full sm:w-72">
            <Search className="w-4 h-4 text-on-card absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search questions, SQL, or session..."
              className="w-full bg-surface border border-white/10 rounded-lg pl-9 pr-3 py-2 text-sm text-white placeholder:text-on-card focus:border-primary focus:outline-none"
            />
          </div>
        </div>

        <div className="space-y-4">
          {sessions.length === 0 ? (
            <div className="glass-card p-10 text-center space-y-3">
              <p className="text-on-card text-sm">
                {q ? `No sessions matching "${search}".` : 'No chat history found in this workspace yet.'}
              </p>
              {!q && (
                <button
                  onClick={() => navigate('/app')}
                  className="px-4 py-2 rounded-lg bg-primary-hover hover:bg-primary text-white text-xs font-semibold transition-colors"
                >
                  Start a Query in AI Chat
                </button>
              )}
            </div>
          ) : (
            sessions.map((session) => (
              <article key={session.session_id} className="glass-card-interactive p-6 space-y-4">
                <header className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span className="inline-flex items-center gap-1.5 font-mono text-xs text-blue-100 bg-primary/15 border border-primary/30 px-2.5 py-0.5 rounded-full">
                      <MessageSquare className="w-3 h-3" />
                      {session.session_id}
                    </span>
                    <span className="font-mono text-xs text-on-card tabular-nums inline-flex items-center gap-1.5">
                      <span>{session.turn_count} interaction(s)</span>
                      {session.updated_at && (
                        <>
                          <span>·</span>
                          <Clock className="w-3 h-3" />
                          <span>{new Date(session.updated_at).toLocaleString()}</span>
                        </>
                      )}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => resumeMutation.mutate(session.session_id)}
                      disabled={resumeMutation.isPending}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-primary-hover hover:bg-primary text-white text-xs font-medium transition-colors"
                    >
                      <Play className="w-3.5 h-3.5" />
                      Resume in Chat
                    </button>
                    {canAnalyze && (
                      <button
                        onClick={() => deleteMutation.mutate(session.session_id)}
                        disabled={deleteMutation.isPending}
                        className="p-1.5 rounded-lg text-on-card hover:text-error hover:bg-error/10 transition-colors"
                        title="Delete session"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </header>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                  <div>
                    <span className="text-[11px] font-semibold text-on-card block mb-1 uppercase tracking-wider">
                      Initial Query
                    </span>
                    <p className="text-on-surface">{session.first_query}</p>
                  </div>
                  {session.turn_count > 1 && (
                    <div>
                      <span className="text-[11px] font-semibold text-on-card block mb-1 uppercase tracking-wider">
                        Latest Query
                      </span>
                      <p className="text-white">{session.last_query}</p>
                    </div>
                  )}
                </div>

                {session.last_sql && (
                  <pre className="p-3 rounded-lg bg-background border border-white/10 font-mono text-xs text-on-surface overflow-x-auto">
                    {session.last_sql}
                  </pre>
                )}
              </article>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
