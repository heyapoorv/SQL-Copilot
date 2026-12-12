import { useState, useRef, useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Send,
  Bot,
  ShieldCheck,
  Play,
  AlertCircle,
  RotateCcw,
  Copy,
  Paperclip,
  CheckCircle2,
  XCircle,
  Undo2,
  AlertTriangle,
  Square,
  Sparkles,
  Code2,
} from 'lucide-react';
import { toast } from 'react-hot-toast';
import { useAppStore } from '../store/useAppStore';
import { chatService } from '../services/chatService';
import { connectionService } from '../services/connectionService';
import ResultChart from '../components/ResultChart';

const INITIAL_WORKFLOW = {
  planner: 'idle',
  schema_agent: 'idle',
  retriever: 'idle',
  sql_generator: 'idle',
  validator: 'idle',
  confirmation: 'idle',
  executor: 'idle',
  insight: 'idle',
};

const NODE_STEPS = [
  { key: 'planner', label: 'Understanding request' },
  { key: 'schema_agent', label: 'Inspecting schema' },
  { key: 'retriever', label: 'Retrieving context' },
  { key: 'sql_generator', label: 'Generating query' },
  { key: 'validator', label: 'Validating safety' },
  { key: 'executor', label: 'Executing / Preparing' },
  { key: 'insight', label: 'Generating insights' },
];

const SQL_STARTER_PROMPTS = [
  'What tables and columns exist in this database?',
  'Show top 5 customers by revenue',
  'Summarize total orders and average order amount',
  'Update customer 1 revenue to 160000',
];

const MONGO_STARTER_PROMPTS = [
  'What collections and fields exist in this database?',
  'Show top 5 documents sorted by amount',
  'Group documents by status and count totals',
];

function looksLikeWriteQuery(queryText, dialect) {
  const cleaned = (queryText || '')
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .replace(/--.*$/gm, ' ')
    .trim();
  if (!cleaned) return false;
  if (dialect === 'mongodb') {
    try {
      const parsed = JSON.parse(cleaned);
      return Boolean(parsed && parsed.operation);
    } catch {
      return false;
    }
  }
  return /^(insert|update|delete)\b/i.test(cleaned);
}

export default function ChatCopilot() {
  const {
    messages,
    addMessage,
    clearConversation,
    conversationId,
    setConversationId,
    activeConnection,
    setActiveConnection,
    settings,
    currentSQL: draftSql,
    setCurrentSQL: setDraftSql,
    queryResult,
    setQueryResult,
    visualization,
    setVisualization,
    insights,
    setInsights,
    pendingAction,
    setPendingAction,
    workflowState: agentState,
    setWorkflowState: setAgentState,
    currentUser,
  } = useAppStore();
  const userRole = currentUser?.role || 'admin';
  const isAdmin = userRole === 'admin';
  const isViewer = userRole === 'viewer';

  const location = useLocation();
  const queryClient = useQueryClient();
  const [input, setInput] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [isExecuting, setIsExecuting] = useState(false);
  const [isActing, setIsActing] = useState(false);
  const [confirmUnfiltered, setConfirmUnfiltered] = useState(false);
  const [validation, setValidation] = useState(null);
  const [rightTab, setRightTab] = useState('all');
  const [expandedMsgSql, setExpandedMsgSql] = useState({});
  const messagesEndRef = useRef(null);
  const abortRef = useRef(null);
  const fileInputRef = useRef(null);
  const inputRef = useRef(null);

  const { data: connData } = useQuery({
    queryKey: ['connections'],
    queryFn: connectionService.listConnections,
  });

  const activeConnMeta = (connData?.connections || []).find((c) => c.id === activeConnection);
  const activeDialect = activeConnMeta?.dialect || settings.dialect;

  const uploadMutation = useMutation({
    mutationFn: (file) => connectionService.uploadDataset(file),
    onSuccess: (res) => {
      setActiveConnection(res.connection.id);
      queryClient.invalidateQueries({ queryKey: ['connections'] });
      toast.success(`Loaded "${res.table_name}" (${res.row_count} rows) via DuckDB!`);
      addMessage({
        role: 'assistant',
        content: `Dataset uploaded as DuckDB table "${res.table_name}" (${res.row_count} rows). Ask me anything about it!`,
      });
    },
  });

  useEffect(() => {
    if (location.state?.prefillPrompt) {
      setInput(location.state.prefillPrompt);
      inputRef.current?.focus();
    }
  }, [location.state]);

  useEffect(() => {
    if (!conversationId) {
      setConversationId(`sess_${Math.random().toString(36).substring(2, 10)}`);
    }
    if (!agentState) {
      setAgentState(INITIAL_WORKFLOW);
    }
  }, [conversationId, setConversationId, agentState, setAgentState]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isStreaming, agentState]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const submitQuestion = async (rawQuestion) => {
    const question = (rawQuestion ?? input).trim();
    if (!question || isStreaming) return;

    const activeSessId = conversationId || `sess_${Math.random().toString(36).substring(2, 10)}`;
    if (!conversationId) setConversationId(activeSessId);

    addMessage({ role: 'user', content: question });
    setInput('');
    setIsStreaming(true);

    setAgentState({ ...INITIAL_WORKFLOW, planner: 'running' });
    setDraftSql(null);
    setValidation(null);
    setInsights(null);
    setQueryResult(null);
    setVisualization(null);
    setPendingAction(null);
    setConfirmUnfiltered(false);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await chatService.streamChat(
        {
          question,
          conversation_id: activeSessId,
          connection_id: activeConnection || 'default',
          dialect: activeDialect,
          strict_mode: settings.strictMode,
          auto_visualize: settings.autoVisualize,
        },
        (eventName, data) => {
          if (eventName.endsWith('_completed')) {
            const node = eventName.replace('_completed', '');
            const prev = useAppStore.getState().workflowState || INITIAL_WORKFLOW;
            const nextState = { ...prev, [node]: data.status === 'error' ? 'error' : 'completed' };

            const seq = NODE_STEPS.map((s) => s.key);
            const idx = seq.indexOf(node);
            if (idx !== -1 && idx < seq.length - 1 && nextState[seq[idx + 1]] === 'idle') {
              nextState[seq[idx + 1]] = 'running';
            }
            setAgentState(nextState);
          } else if (eventName === 'completed') {
            setIsStreaming(false);
            if (data.sql) setDraftSql(data.sql);
            if (data.validation) setValidation(data.validation);
            if (data.insights) setInsights(data.insights);
            if (data.visualization) setVisualization(data.visualization);
            if (data.pending_action) setPendingAction(data.pending_action);
            if (data.columns || data.data) {
              setQueryResult({
                columns: data.columns || [],
                rows: data.data || [],
                metadata: data.metadata || {},
              });
            }

            const replyText =
              data.assistant_message ||
              data.insights?.summary ||
              (data.success === false
                ? data.metadata?.error || 'Could not complete request.'
                : 'Here is your generated analysis and query.');

            addMessage({
              role: data.success === false ? 'error' : 'assistant',
              content: replyText,
              sql: data.sql || '',
            });
          } else if (eventName === 'error') {
            setIsStreaming(false);
            const errMsg = data.error || 'Workflow execution failed.';
            addMessage({ role: 'error', content: `Error: ${errMsg}` });
            toast.error(`Agent Error: ${errMsg}`);
          }
        },
        controller.signal
      );
    } catch (err) {
      if (err.name === 'AbortError') {
        toast('Generation stopped.');
      } else {
        console.error(err);
        addMessage({ role: 'error', content: `Error: ${err.message}` });
        toast.error(err.message || 'Network error while generating response.');
      }
      setIsStreaming(false);
    } finally {
      setIsStreaming(false);
    }
  };

  const handleStopStreaming = () => {
    abortRef.current?.abort();
    setIsStreaming(false);
  };

  const handleExecuteDraft = async () => {
    if (!draftSql?.trim() || isExecuting) return;
    setIsExecuting(true);
    try {
      if (looksLikeWriteQuery(draftSql, activeDialect)) {
        const res = await chatService.proposeWrite({
          sql: draftSql,
          connection_id: activeConnection || 'default',
          dialect: activeDialect,
          conversation_id: conversationId || 'manual',
        });
        setPendingAction(res.pending_action);
        setConfirmUnfiltered(false);
        toast.success('Write action prepared. Please approve or reject it.');
      } else {
        const res = await chatService.executeSql({
          sql: draftSql,
          connection_id: activeConnection || 'default',
          dialect: activeDialect,
          auto_visualize: settings.autoVisualize,
        });
        if (res.success) {
          setQueryResult(res.data);
          setVisualization(res.visualization || { type: 'table' });
          toast.success(`Query returned ${res.data?.rows?.length ?? 0} row(s).`);
        } else {
          toast.error(res.error || 'Query execution failed.');
        }
      }
    } catch {
      // handled by axios interceptor
    } finally {
      setIsExecuting(false);
    }
  };

  const handleApproveAction = async () => {
    if (!pendingAction?.action_id || isActing) return;
    setIsActing(true);
    try {
      const res = await chatService.confirmWrite(pendingAction.action_id, {
        query_override: draftSql || pendingAction.query,
        confirm_unfiltered: confirmUnfiltered,
      });
      setPendingAction({
        ...pendingAction,
        status: 'executed',
        affected_rows: res.affected_rows,
        rollback_available: res.rollback_available,
      });
      toast.success(`Executed ${res.operation_type}: ${res.affected_rows} row(s) affected.`);
      addMessage({
        role: 'assistant',
        content: `Approved & executed ${res.operation_type} on ${res.target_table} (${res.affected_rows} row(s) affected).`,
      });
    } catch {
      // handled by axios interceptor
    } finally {
      setIsActing(false);
    }
  };

  const handleRejectAction = async () => {
    if (!pendingAction?.action_id || isActing) return;
    setIsActing(true);
    try {
      await chatService.rejectWrite(pendingAction.action_id);
      setPendingAction({ ...pendingAction, status: 'rejected' });
      toast.success('Write action rejected.');
      addMessage({
        role: 'assistant',
        content: `Rejected proposed ${pendingAction.operation_type} on ${pendingAction.target_table}. No changes were made.`,
      });
    } catch {
      // handled by axios interceptor
    } finally {
      setIsActing(false);
    }
  };

  const handleRollbackAction = async () => {
    if (!pendingAction?.action_id || isActing) return;
    setIsActing(true);
    try {
      const res = await chatService.rollbackWrite(pendingAction.action_id);
      setPendingAction({ ...pendingAction, status: 'rolled_back', rollback_available: false });
      toast.success(`Rolled back! Restored ${res.restored_rows} row(s).`);
      addMessage({
        role: 'assistant',
        content: `Rolled back ${pendingAction.operation_type} on ${pendingAction.target_table} (${res.restored_rows} row(s) restored).`,
      });
    } catch {
      // handled by axios interceptor
    } finally {
      setIsActing(false);
    }
  };

  const handleCopyText = async (text, label = 'Copied to clipboard.') => {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      toast.success(label);
    } catch {
      toast.error('Failed to copy.');
    }
  };

  const handleFileChange = (e) => {
    const file = e.target.files?.[0];
    if (file) {
      uploadMutation.mutate(file);
    }
    e.target.value = '';
  };

  const StatusIcon = ({ status }) => {
    if (status === 'completed') return <ShieldCheck size={16} className="text-success shrink-0" />;
    if (status === 'error') return <AlertCircle size={16} className="text-error shrink-0" />;
    if (status === 'running') {
      return <div className="w-4 h-4 rounded-full border-2 border-primary border-t-transparent animate-spin shrink-0" />;
    }
    return <div className="w-4 h-4 rounded-full border-2 border-on-card shrink-0" />;
  };

  const currentFlow = agentState || INITIAL_WORKFLOW;
  const starterPrompts = activeDialect === 'mongodb' ? MONGO_STARTER_PROMPTS : SQL_STARTER_PROMPTS;

  return (
    <div className="flex h-full w-full overflow-hidden">
      {/* Middle: Chat Area */}
      <div className="flex-1 flex flex-col relative bg-background border-r border-white/10 min-w-0">
        <div className="px-6 py-2.5 border-b border-white/10 flex items-center justify-between bg-surface/50 gap-4">
          <div className="text-xs font-mono flex items-center gap-2 min-w-0">
            <span className="text-on-card truncate">{conversationId || 'new session'}</span>
            <span className="inline-flex items-center px-2.5 py-0.5 rounded-full bg-primary/15 border border-primary/30 text-blue-100 uppercase font-semibold">
              {activeDialect}
            </span>
            {activeConnMeta && !activeConnMeta.read_only && (
              <span className="inline-flex items-center px-2.5 py-0.5 rounded-full bg-warning/15 border border-warning/30 text-warning uppercase font-semibold">
                HITL Write Ready
              </span>
            )}
          </div>
          <button
            onClick={clearConversation}
            disabled={isStreaming}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-white px-3 py-1.5 rounded-lg bg-surface-high hover:bg-outline border border-white/10 transition-colors disabled:opacity-50 shrink-0"
          >
            <RotateCcw size={13} />
            New Chat
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 lg:p-8 space-y-6">
          {messages.length === 0 && !isStreaming && (
            <div className="h-full flex items-center justify-center text-center">
              <div className="max-w-xl space-y-5">
                <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-primary/20 to-accent/20 border border-primary/30 flex items-center justify-center mx-auto">
                  <Bot className="w-6 h-6 text-primary" />
                </div>
                <div className="space-y-1.5">
                  <h2 className="text-xl font-bold text-white">Ask anything about your data</h2>
                  <p className="text-sm text-on-card">
                    Query, visualize, or propose Human-in-the-Loop CRUD changes on{' '}
                    <span className="text-white font-medium">{activeConnMeta?.name || activeConnection}</span>, or attach a CSV/Excel/Parquet file.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-2 text-left">
                  {starterPrompts.map((promptText) => (
                    <button
                      key={promptText}
                      onClick={() => submitQuestion(promptText)}
                      className="glass-card-interactive p-3.5 text-xs text-on-surface hover:text-white flex items-start gap-2.5 text-left"
                    >
                      <Sparkles className="w-3.5 h-3.5 text-primary shrink-0 mt-0.5" />
                      <span>{promptText}</span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {messages.map((msg, i) => (
            <div key={i} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div
                className={`max-w-xl rounded-xl px-4 py-3 text-sm whitespace-pre-wrap space-y-2.5 ${
                  msg.role === 'user'
                    ? 'bg-primary/15 border border-primary/30 text-white'
                    : msg.role === 'error'
                      ? 'bg-error/10 border border-error/30 text-red-200'
                      : 'glass-card text-on-surface'
                }`}
              >
                {msg.role === 'assistant' && (
                  <div className="flex items-center gap-1.5 text-xs font-medium text-blue-100">
                    <Bot size={15} className="text-primary" />
                    <span>SQL Copilot</span>
                  </div>
                )}
                <div className="leading-relaxed">{msg.content}</div>

                {msg.role === 'assistant' && (
                  <div className="flex items-center gap-2 pt-1 border-t border-white/[0.06] text-[11px] text-on-card">
                    <button
                      onClick={() => handleCopyText(msg.content, 'Response copied.')}
                      className="inline-flex items-center gap-1 hover:text-white transition-colors"
                    >
                      <Copy size={11} />
                      Copy
                    </button>
                    {msg.sql && (
                      <button
                        onClick={() =>
                          setExpandedMsgSql((prev) => ({ ...prev, [i]: !prev[i] }))
                        }
                        className="inline-flex items-center gap-1 text-primary hover:underline"
                      >
                        <Code2 size={11} />
                        {expandedMsgSql[i] ? 'Hide query' : 'Show query'}
                      </button>
                    )}
                  </div>
                )}

                {msg.sql && expandedMsgSql[i] && (
                  <pre className="p-2.5 rounded-lg bg-background/80 border border-white/10 font-mono text-[11px] text-primary overflow-x-auto">
                    {msg.sql}
                  </pre>
                )}
              </div>
            </div>
          ))}

          {isStreaming && (
            <div className="flex justify-start">
              <div className="max-w-[90%] w-full flex gap-4">
                <div className="w-10 h-10 rounded-xl bg-primary flex items-center justify-center text-white shrink-0 shadow-[0_0_15px_rgba(59,130,246,0.5)]">
                  <Bot size={20} />
                </div>
                <div className="flex-1 space-y-4">
                  <div className="glass-card p-6 border-primary/25 relative overflow-hidden">
                    <h3 className="text-primary font-semibold text-sm mb-4 flex items-center gap-2">
                      Live Agent Workflow
                      <span className="flex h-2 w-2 rounded-full bg-primary animate-ping" />
                    </h3>
                    <div className="grid grid-cols-2 gap-3">
                      {NODE_STEPS.map((step) => {
                        const st = currentFlow[step.key] || 'idle';
                        return (
                          <div
                            key={step.key}
                            className={`flex items-center gap-2 text-xs ${
                              st === 'completed'
                                ? 'text-success'
                                : st === 'error'
                                  ? 'text-error'
                                  : st === 'running'
                                    ? 'text-primary'
                                    : 'text-on-card'
                            }`}
                          >
                            <StatusIcon status={st} />
                            {step.label}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>

        {/* Input Area */}
        <div className="px-6 pb-5 pt-2">
          <div className="max-w-3xl mx-auto space-y-1.5">
            {isViewer && (
              <div className="px-3 py-2 rounded-lg bg-warning/10 border border-warning/30 text-xs text-warning text-center">
                Viewer access is read-only. Ask a workspace Admin to upgrade your role to run queries.
              </div>
            )}
            <div className="relative group">
              <div className="absolute -inset-1 bg-gradient-to-r from-primary/20 to-accent/20 rounded-2xl blur opacity-25 group-hover:opacity-50 transition duration-700" />
              <div className="relative glass-card p-2 flex items-end gap-2">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".csv,.xlsx,.xls,.parquet"
                  className="hidden"
                  onChange={handleFileChange}
                />
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={isViewer || uploadMutation.isPending}
                  className="p-3 text-on-card hover:text-primary transition-colors disabled:opacity-40"
                  title="Upload CSV, Excel, or Parquet (DuckDB)"
                >
                  <Paperclip size={19} />
                </button>
                <textarea
                  ref={inputRef}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  disabled={isViewer}
                  onKeyDown={(e) =>
                    e.key === 'Enter' && !e.shiftKey && !isViewer && (e.preventDefault(), submitQuestion())
                  }
                  className="flex-1 bg-transparent border-none focus:ring-0 text-white placeholder:text-on-card py-3 px-1 resize-none h-[54px] focus:outline-none text-sm disabled:opacity-50"
                  placeholder={
                    isViewer
                      ? 'Read-only viewer mode'
                      : `Ask a question or request a write (${activeDialect})...`
                  }
                />
                {isStreaming ? (
                  <button
                    type="button"
                    onClick={handleStopStreaming}
                    className="bg-error/90 hover:bg-error text-white w-10 h-10 rounded-xl flex items-center justify-center transition-all mb-1 mr-1"
                    title="Stop generating"
                  >
                    <Square size={15} />
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => submitQuestion()}
                    disabled={isViewer || !input.trim()}
                    className="bg-primary text-white w-10 h-10 rounded-xl flex items-center justify-center hover:bg-primary-hover active:scale-95 transition-all shadow-lg shadow-primary/20 mb-1 mr-1 disabled:opacity-40 disabled:scale-100"
                    title="Send (Enter)"
                  >
                    <Send size={17} />
                  </button>
                )}
              </div>
            </div>
            <div className="flex justify-between px-2 text-[11px] text-on-card/80">
              <span>Enter to send • Shift+Enter for new line</span>
              <span>Paperclip uploads CSV / Excel / Parquet</span>
            </div>
          </div>
        </div>
      </div>

      {/* Right: Context, HITL Approval & Results Panel */}
      <div className="w-[440px] bg-surface/60 flex flex-col shrink-0 overflow-hidden">
        <div className="p-4 border-b border-white/10">
          <div className="rounded-xl bg-background border border-white/10 overflow-hidden">
            <div className="px-4 py-2 bg-surface border-b border-white/10 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="px-2 py-0.5 bg-primary/15 border border-primary/30 text-blue-100 rounded font-mono text-[11px] font-medium uppercase">
                  {activeDialect === 'mongodb' ? 'MQL' : activeDialect}
                </span>
                {validation && (
                  <span
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold uppercase ${
                      validation.valid
                        ? 'bg-success/15 border border-success/30 text-success'
                        : 'bg-error/15 border border-error/30 text-error'
                    }`}
                  >
                    <span
                      className={`w-1.5 h-1.5 rounded-full ${
                        validation.valid ? 'bg-success' : 'bg-error'
                      }`}
                    />
                    {validation.status}
                  </span>
                )}
              </div>
              {draftSql && (
                <button
                  onClick={() => handleCopyText(draftSql, 'Query copied to clipboard.')}
                  className="p-1 rounded hover:bg-white/5 text-on-card hover:text-white transition-colors"
                  title="Copy Query"
                >
                  <Copy size={14} />
                </button>
              )}
            </div>
            <textarea
              value={draftSql || ''}
              onChange={(e) => setDraftSql(e.target.value)}
              placeholder="Generated query appears here (you can also edit and run directly)..."
              rows={5}
              className="w-full bg-background border-0 p-3.5 font-mono text-xs leading-relaxed text-white placeholder:text-on-card/70 focus:outline-none focus:ring-0 resize-y"
            />
          </div>
        </div>

        {/* Panel Filter Tabs */}
        <div className="px-4 pt-2.5 pb-1.5 flex gap-1.5 border-b border-white/10">
          {[
            { id: 'all', label: 'All' },
            { id: 'results', label: `Results${queryResult?.rows ? ` (${queryResult.rows.length})` : ''}` },
            { id: 'insights', label: 'Insights & Checks' },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setRightTab(tab.id)}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-medium transition-colors ${
                rightTab === tab.id
                  ? 'bg-primary/20 border border-primary/30 text-blue-100'
                  : 'text-on-card hover:text-white hover:bg-white/5 border border-transparent'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="p-4 flex-1 space-y-4 overflow-y-auto">
          {/* Human-in-the-Loop Write Confirmation Card */}
          {pendingAction && (
            <div className="p-4 rounded-xl bg-card/85 backdrop-blur-md border border-warning/60 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="px-2 py-0.5 rounded bg-warning/20 border border-warning/40 font-mono text-[11px] font-semibold uppercase text-warning">
                    {pendingAction.operation_type}
                  </span>
                  <span className="text-sm font-semibold text-white">HITL Write Approval</span>
                </div>
                {pendingAction.estimated_rows !== null && pendingAction.estimated_rows !== undefined ? (
                  <span className="font-mono text-xs text-warning tabular-nums">
                    ~{pendingAction.estimated_rows} rows
                  </span>
                ) : (
                  <span className="font-mono text-[11px] text-on-card uppercase">{pendingAction.status}</span>
                )}
              </div>

              <div className="text-xs text-on-surface space-y-1">
                <div>
                  Target: <code className="font-mono text-white">{pendingAction.target_table || '—'}</code>
                </div>
                <div className="text-warning flex items-center gap-1.5">
                  <AlertTriangle size={13} className="shrink-0" />
                  <span>Status: {pendingAction.status}. Pre-write backup snapshot created on approval.</span>
                </div>
              </div>

              {pendingAction.warnings?.length > 0 && (
                <ul className="text-xs text-amber-200 list-disc pl-4 space-y-1">
                  {pendingAction.warnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              )}

              {pendingAction.status === 'pending' && pendingAction.missing_where && (
                <label className="flex items-center gap-2 text-xs text-red-200 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={confirmUnfiltered}
                    onChange={(e) => setConfirmUnfiltered(e.target.checked)}
                    className="rounded border-white/20 bg-surface"
                  />
                  Confirm unfiltered write (affects all rows/documents)
                </label>
              )}

              {pendingAction.status === 'pending' && !isAdmin && (
                <div className="p-2 rounded bg-warning/15 border border-warning/30 text-[11px] text-warning">
                  Admin Approval Required: Only a workspace Admin can approve &amp; execute writes (review in Admin &amp; Audit). Analysts may cancel below.
                </div>
              )}

              {pendingAction.status === 'pending' && (
                <div className="flex gap-2 pt-2 border-t border-white/10">
                  <button
                    onClick={handleApproveAction}
                    disabled={
                      !isAdmin ||
                      isActing ||
                      pendingAction.read_only_connection ||
                      (pendingAction.missing_where && !confirmUnfiltered)
                    }
                    className="flex-1 py-2 rounded-lg bg-emerald-600 hover:bg-success text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors disabled:opacity-50"
                    title={!isAdmin ? 'Admin role required to approve & execute' : 'Approve & Execute'}
                  >
                    <CheckCircle2 size={14} />
                    {isActing ? 'Running...' : 'Approve & Execute'}
                  </button>
                  <button
                    onClick={handleRejectAction}
                    disabled={isViewer || isActing}
                    className="px-3 py-2 rounded-lg bg-red-600 hover:bg-error text-white text-xs font-semibold inline-flex items-center gap-1 transition-colors disabled:opacity-50"
                  >
                    <XCircle size={14} />
                    Reject
                  </button>
                </div>
              )}

              {pendingAction.status === 'executed' && pendingAction.rollback_available && (
                <button
                  onClick={handleRollbackAction}
                  disabled={!isAdmin || isActing}
                  className="w-full py-2 rounded-lg bg-surface-high hover:bg-outline border border-white/10 text-on-surface text-xs font-medium inline-flex items-center justify-center gap-1.5 transition-colors disabled:opacity-50"
                  title={!isAdmin ? 'Admin role required to roll back' : 'Rollback Changes'}
                >
                  <Undo2 size={14} />
                  {isActing ? 'Rolling back...' : 'Rollback Changes'}
                </button>
              )}
            </div>
          )}

          {(rightTab === 'all' || rightTab === 'insights') && validation && (
            <div>
              <h4 className="text-xs font-bold text-on-card uppercase mb-2">Validation</h4>
              <div className="p-3 rounded-xl bg-card border border-white/10 text-sm space-y-2">
                <div className="flex justify-between items-center">
                  <span className="flex gap-2 items-center text-on-card">
                    <ShieldCheck size={16} className={validation.valid ? 'text-success' : 'text-error'} />
                    Status
                  </span>
                  <span className={validation.valid ? 'text-success font-medium' : 'text-error font-medium'}>
                    {validation.status}
                  </span>
                </div>
                {validation.errors?.length > 0 && (
                  <ul className="text-xs text-red-300 list-disc pl-4 space-y-1">
                    {validation.errors.map((err, idx) => (
                      <li key={idx}>{err}</li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}

          {(rightTab === 'all' || rightTab === 'results') && queryResult?.rows && (
            <div>
              <div className="flex items-center justify-between mb-2">
                <h4 className="text-xs font-bold text-on-card uppercase">Query Results</h4>
                <span className="font-mono text-xs text-on-card tabular-nums">{queryResult.rows.length} row(s)</span>
              </div>
              <ResultChart
                visualization={visualization}
                columns={queryResult.columns || []}
                rows={queryResult.rows || []}
              />
            </div>
          )}

          {(rightTab === 'all' || rightTab === 'insights') && insights?.summary && (
            <div className="p-4 rounded-xl bg-accent/15 border border-accent/30 text-xs text-on-surface space-y-2">
              <div className="flex items-center gap-1.5 text-sm font-semibold text-white">
                <Sparkles size={15} className="text-purple-200" />
                <span>AI Insights</span>
              </div>
              <p className="text-on-surface leading-relaxed">{insights.summary}</p>
              {insights.key_findings?.length > 0 && (
                <ul className="list-disc pl-4 space-y-1 text-on-surface">
                  {insights.key_findings.map((f, idx) => (
                    <li key={idx}>{f}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {!pendingAction && !validation && !queryResult?.rows && !insights?.summary && (
            <div className="py-10 text-center text-xs text-on-card/80">
              Validation status, charts, data tables, and insights will appear here after running a query.
            </div>
          )}
        </div>

        <div className="p-4 border-t border-white/10 bg-surface">
          <button
            onClick={handleExecuteDraft}
            disabled={isViewer || !draftSql?.trim() || isExecuting || isStreaming}
            className="w-full bg-emerald-600 hover:bg-success text-white py-2.5 rounded-lg font-semibold text-sm flex justify-center gap-2 items-center disabled:opacity-45 disabled:grayscale transition-colors"
          >
            <Play size={16} />
            {isExecuting ? 'Executing...' : 'Execute Query'}
          </button>
        </div>
      </div>
    </div>
  );
}
