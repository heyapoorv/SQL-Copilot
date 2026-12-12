import { useQuery } from '@tanstack/react-query';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, LineChart, Line, CartesianGrid } from 'recharts';
import { Activity, Database, CheckCircle, Clock, Calendar } from 'lucide-react';
import { queryService } from '../services/queryService';

export default function Dashboard() {
  const { data: dashboardData, isLoading, isError, error } = useQuery({
    queryKey: ['dashboardMetrics'],
    queryFn: queryService.getDashboardMetrics,
    refetchInterval: 30000 // refresh every 30 seconds
  });

  if (isLoading) {
    return (
      <div className="p-8 h-full bg-background flex flex-col space-y-8 animate-pulse">
        <div className="h-10 bg-white/5 w-1/3 rounded-lg"></div>
        <div className="grid grid-cols-4 gap-6">
          {[...Array(4)].map((_, i) => (
            <div key={i} className="glass-card p-6 h-32 bg-white/5"></div>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-6 h-96">
          <div className="glass-card p-6 bg-white/5"></div>
          <div className="glass-card p-6 bg-white/5"></div>
        </div>
      </div>
    );
  }

  if (isError || !dashboardData) {
    return (
      <div className="p-8 text-white h-full bg-background flex flex-col items-center justify-center">
        <Activity className="w-12 h-12 text-red-500 mb-4" />
        <p className="text-xl">Failed to load dashboard data.</p>
        <p className="text-sm text-gray-400 mt-2">{error?.message}</p>
      </div>
    );
  }

  return (
    <div className="p-6 lg:p-8 h-full overflow-y-auto bg-background">
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-white tracking-tight">System Performance Dashboard</h1>
            <p className="text-sm text-on-card mt-1">
              Real-time query throughput, AST accuracy, and table utilization across connected engines.
            </p>
          </div>
          <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-card border border-white/10 text-xs font-medium text-on-surface">
            <Calendar className="w-3.5 h-3.5 text-on-card" />
            Live Metrics
          </span>
        </div>

        {/* Metric Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {dashboardData.metrics.map((m, i) => (
            <div key={i} className="glass-card-interactive p-6 flex flex-col justify-between gap-2">
              <div className="flex justify-between items-center">
                <h3 className="text-xs font-medium text-on-card">{m.title}</h3>
                {m.title === "Total Queries" && <Database className={`w-5 h-5 ${m.color}`} />}
                {m.title === "Avg Response Time" && <Clock className={`w-5 h-5 ${m.color}`} />}
                {m.title === "SQL Accuracy" && <Activity className={`w-5 h-5 ${m.color}`} />}
                {m.title === "Successful Executions" && <CheckCircle className={`w-5 h-5 ${m.color}`} />}
              </div>
              <p className="font-mono text-3xl font-semibold text-white tabular-nums">{m.val}</p>
            </div>
          ))}
        </div>

        {/* Charts */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="glass-card p-6 flex flex-col h-96">
            <div className="mb-4">
              <h3 className="text-base font-semibold text-white">Query Volume Over Time</h3>
              <p className="text-xs text-on-card">Natural-language to SQL/MQL executions</p>
            </div>
            <div className="flex-1 min-h-0">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={dashboardData.queryVolume}>
                  <CartesianGrid stroke="#293040" strokeDasharray="4 4" vertical={false} />
                  <XAxis dataKey="name" stroke="#9CA3AF" fontSize={12} />
                  <YAxis stroke="#9CA3AF" fontSize={12} />
                  <Tooltip contentStyle={{ backgroundColor: '#151B2B', borderColor: '#293040', color: '#fff', borderRadius: '8px' }} />
                  <Line type="monotone" dataKey="queries" stroke="#3B82F6" strokeWidth={2.5} dot={{ r: 4, fill: '#3B82F6' }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
          <div className="glass-card p-6 flex flex-col h-96">
            <div className="mb-4">
              <h3 className="text-base font-semibold text-white">Most Used Tables</h3>
              <p className="text-xs text-on-card">Top queried tables & collections by hit count</p>
            </div>
            <div className="flex-1 min-h-0">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={dashboardData.usedTables}>
                  <CartesianGrid stroke="#293040" strokeDasharray="4 4" vertical={false} />
                  <XAxis dataKey="name" stroke="#9CA3AF" fontSize={12} />
                  <YAxis stroke="#9CA3AF" fontSize={12} />
                  <Tooltip contentStyle={{ backgroundColor: '#151B2B', borderColor: '#293040', color: '#fff', borderRadius: '8px' }} />
                  <Bar dataKey="queries" fill="#8B5CF6" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
