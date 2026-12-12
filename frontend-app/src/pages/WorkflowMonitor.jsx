import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Network, Activity, CheckCircle2, XCircle, Clock, ArrowRight } from 'lucide-react';
import { queryService } from '../services/queryService';

export default function WorkflowMonitor() {
  const [selectedId, setSelectedId] = useState(null);

  const { data: workflowData, isLoading, isError, error } = useQuery({
    queryKey: ['workflowStatus'],
    queryFn: queryService.getWorkflowStatus,
    refetchInterval: 5000,
  });

  if (isLoading) {
    return (
      <div className="p-6 lg:p-8 h-full bg-background flex flex-col space-y-6 animate-pulse">
        <div className="h-10 bg-white/5 w-1/4 rounded-lg" />
        <div className="grid grid-cols-1 xl:grid-cols-[1fr_360px] gap-6 flex-1">
          <div className="rounded-xl bg-white/5 min-h-[400px]" />
          <div className="space-y-6">
            <div className="glass-card p-6 h-48 bg-white/5" />
            <div className="glass-card p-6 h-48 bg-white/5" />
          </div>
        </div>
      </div>
    );
  }

  if (isError || !workflowData) {
    return (
      <div className="p-8 h-full bg-background flex items-center justify-center">
        <div className="text-center">
          <Activity className="w-12 h-12 text-error mb-4 mx-auto" />
          <p className="text-xl text-white">Failed to load workflow data.</p>
          <p className="text-sm text-on-card mt-2">{error?.message}</p>
        </div>
      </div>
    );
  }

  const workflows = workflowData.activeWorkflows || [];
  const selectedWorkflow = workflows.find((wf) => wf.id === selectedId) || workflows[0] || null;
  const agentPerf = workflowData.agentPerformance || [];

  return (
    <div className="h-full grid grid-cols-1 xl:grid-cols-[1fr_360px] bg-background overflow-y-auto xl:overflow-hidden">
      {/* Left Live Trace Canvas */}
      <section className="p-6 lg:p-8 flex flex-col gap-6 border-b xl:border-b-0 xl:border-r border-white/10 overflow-y-auto min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold text-white tracking-tight">AI Workflow Monitor</h1>
            <p className="text-sm text-on-card mt-0.5">
              Live multi-agent execution trace{' '}
              {selectedWorkflow && (
                <>
                  for <span className="font-mono text-white">{selectedWorkflow.id}</span>
                </>
              )}
            </p>
          </div>
          {selectedWorkflow && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-success/15 border border-success/30 font-mono text-xs text-success tabular-nums">
              {selectedWorkflow.status} · {selectedWorkflow.time}
            </span>
          )}
        </div>

        <div className="glass-card p-6 flex-1 flex flex-col justify-center min-h-[360px]">
          {!selectedWorkflow ? (
            <div className="text-center text-on-card space-y-2">
              <Network className="w-10 h-10 mx-auto text-primary/60" />
              <p className="text-white font-medium">No workflow runs recorded yet</p>
              <p className="text-xs">Send a question in AI Chat to inspect live LangGraph execution traces.</p>
            </div>
          ) : (
            <div className="space-y-6">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-4">
                <div>
                  <div className="text-[11px] uppercase tracking-wider text-on-card">Selected Trace</div>
                  <div className="text-lg font-semibold text-white font-mono">{selectedWorkflow.id}</div>
                </div>
                <span className="px-2.5 py-1 rounded-full bg-primary/15 border border-primary/30 text-xs text-blue-100 font-medium">
                  {selectedWorkflow.intent}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-x-2 gap-y-4">
                {(selectedWorkflow.nodes || []).map((nodeStep, idx) => {
                  const isFailed = nodeStep.status === 'Failed';
                  return (
                    <div key={`${nodeStep.node}-${idx}`} className="flex items-center gap-2">
                      <div
                        className={`bg-background border rounded-lg px-3.5 py-2.5 flex items-center gap-2.5 ${
                          isFailed ? 'border-error/50' : 'border-success/40'
                        }`}
                      >
                        {isFailed ? (
                          <XCircle className="w-4 h-4 text-error shrink-0" />
                        ) : (
                          <CheckCircle2 className="w-4 h-4 text-success shrink-0" />
                        )}
                        <div>
                          <p className="text-xs font-medium text-white">{nodeStep.node}</p>
                          <p className="font-mono text-[11px] text-on-card tabular-nums flex items-center gap-1">
                            <Clock className="w-3 h-3" />
                            {nodeStep.duration_ms} ms
                          </p>
                        </div>
                      </div>
                      {idx < selectedWorkflow.nodes.length - 1 && (
                        <ArrowRight className="w-4 h-4 text-on-card shrink-0" />
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </section>

      {/* Right Panel: Recent Workflows & Agent Performance */}
      <aside className="p-6 bg-surface/40 flex flex-col gap-6 overflow-y-auto">
        <section className="space-y-3">
          <h2 className="text-sm font-semibold text-white">Recent Workflows</h2>
          <div className="space-y-2">
            {workflows.length === 0 && (
              <div className="text-xs text-on-card">No recent sessions.</div>
            )}
            {workflows.map((wf) => (
              <button
                key={wf.id}
                onClick={() => setSelectedId(wf.id)}
                className={`w-full text-left flex justify-between items-center p-3 rounded-lg border transition-colors ${
                  selectedWorkflow?.id === wf.id
                    ? 'bg-primary/15 border-primary/30'
                    : 'bg-card/85 border-white/10 hover:border-white/20'
                }`}
              >
                <div className="min-w-0 pr-2">
                  <div className="text-xs font-medium text-white truncate font-mono">{wf.id}</div>
                  <div className="text-xs text-on-card truncate">{wf.current_node}</div>
                </div>
                <div className="text-right shrink-0">
                  <div
                    className={`font-mono text-xs font-semibold ${
                      wf.status === 'Failed'
                        ? 'text-error'
                        : wf.status === 'Running'
                          ? 'text-warning'
                          : 'text-success'
                    }`}
                  >
                    {wf.status}
                  </div>
                  <div className="font-mono text-[11px] text-on-card tabular-nums">{wf.time}</div>
                </div>
              </button>
            ))}
          </div>
        </section>

        <section className="space-y-4 pt-4 border-t border-white/10">
          <h2 className="text-sm font-semibold text-white">Agent Performance</h2>
          <div className="space-y-3">
            {agentPerf.length === 0 && (
              <div className="text-xs text-on-card">No performance metrics recorded yet.</div>
            )}
            {agentPerf.map((agent) => (
              <div key={agent.agent} className="space-y-1.5">
                <div className="flex justify-between items-center font-mono text-xs">
                  <span className="text-on-surface">{agent.agent}</span>
                  <span className="text-white tabular-nums">
                    {agent.successRate}% · {agent.avgLatencyMs} ms
                  </span>
                </div>
                <div className="h-2 w-full rounded-full bg-surface overflow-hidden">
                  <div
                    className="h-full bg-primary rounded-full"
                    style={{ width: `${Math.min(100, agent.successRate)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </section>
      </aside>
    </div>
  );
}
