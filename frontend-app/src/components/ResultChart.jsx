import {
  BarChart,
  Bar,
  LineChart,
  Line,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';
import { Download } from 'lucide-react';
import { downloadCsv } from '../utils/csvExport';

const PIE_COLORS = ['#3B82F6', '#8B5CF6', '#10B981', '#F59E0B', '#EF4444'];

export default function ResultChart({ visualization, columns = [], rows = [] }) {
  if (!rows.length) {
    return null;
  }

  const chartType = visualization?.type || 'table';

  if (chartType === 'kpi_card' && visualization?.metric !== undefined) {
    return (
      <div className="space-y-3">
        <div className="p-4 rounded-xl bg-primary/10 border border-primary/20 flex items-center justify-between">
          <div>
            <div className="text-xs uppercase tracking-wider text-on-card mb-1">
              {visualization.metric}
            </div>
            <div className="text-2xl font-bold text-white">
              {typeof visualization.value === 'number'
                ? visualization.value.toLocaleString()
                : String(visualization.value)}
            </div>
          </div>
          <button
            onClick={() => downloadCsv('query_results', columns, rows)}
            className="inline-flex items-center gap-1 text-xs px-2.5 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 text-white"
            title="Download CSV"
          >
            <Download className="w-3.5 h-3.5" />
            CSV
          </button>
        </div>
      </div>
    );
  }

  const xKey = visualization?.x_axis;
  const yKey = visualization?.y_axis;

  if ((chartType === 'bar' || chartType === 'line' || chartType === 'pie') && xKey && yKey) {
    const chartData = rows.slice(0, 50).map((r) => ({
      ...r,
      [yKey]: Number(r[yKey]) || 0,
    }));

    return (
      <div className="space-y-4">
        <div className="h-56 w-full bg-background/60 rounded-xl border border-white/5 p-3">
          <ResponsiveContainer width="100%" height="100%">
            {chartType === 'line' ? (
              <LineChart data={chartData}>
                <XAxis dataKey={xKey} stroke="#9CA3AF" fontSize={11} />
                <YAxis stroke="#9CA3AF" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#151B2B', borderColor: '#374151', color: '#fff' }} />
                <Line type="monotone" dataKey={yKey} stroke="#3B82F6" strokeWidth={2.5} dot={{ r: 3 }} />
              </LineChart>
            ) : chartType === 'pie' ? (
              <PieChart>
                <Pie
                  data={chartData}
                  dataKey={yKey}
                  nameKey={xKey}
                  cx="50%"
                  cy="50%"
                  outerRadius={75}
                  label={({ name }) => String(name)}
                >
                  {chartData.map((_, idx) => (
                    <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip contentStyle={{ backgroundColor: '#151B2B', borderColor: '#374151', color: '#fff' }} />
              </PieChart>
            ) : (
              <BarChart data={chartData}>
                <XAxis dataKey={xKey} stroke="#9CA3AF" fontSize={11} />
                <YAxis stroke="#9CA3AF" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#151B2B', borderColor: '#374151', color: '#fff' }} />
                <Bar dataKey={yKey} fill="#8B5CF6" radius={[4, 4, 0, 0]} />
              </BarChart>
            )}
          </ResponsiveContainer>
        </div>

        <DataTable columns={columns} rows={rows} />
      </div>
    );
  }

  return <DataTable columns={columns} rows={rows} />;
}

function DataTable({ columns, rows }) {
  if (!columns.length || !rows.length) return null;

  return (
    <div className="space-y-2">
      <div className="flex justify-end">
        <button
          onClick={() => downloadCsv('query_results', columns, rows)}
          className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-lg bg-white/5 hover:bg-white/10 border border-white/10 text-on-card hover:text-white transition-colors"
        >
          <Download className="w-3.5 h-3.5" />
          Export CSV
        </button>
      </div>
      <div className="overflow-x-auto rounded-xl border border-white/5 bg-background/60 max-h-64">
        <table className="w-full text-left text-xs whitespace-nowrap">
          <thead className="bg-white/5 text-on-card sticky top-0">
            <tr>
              {columns.map((col) => (
                <th key={col} className="px-3 py-2 font-medium">
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-white/5">
            {rows.slice(0, 50).map((row, rIdx) => (
              <tr key={rIdx} className="hover:bg-white/5">
                {columns.map((col) => (
                  <td key={col} className="px-3 py-2 text-white max-w-[180px] truncate">
                    {row[col] === null || row[col] === undefined ? '—' : String(row[col])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
