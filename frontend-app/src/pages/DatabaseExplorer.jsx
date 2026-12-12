import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Table,
  Columns,
  Eye,
  RefreshCw,
  Key,
  Download,
  Search,
  Sparkles,
} from 'lucide-react';
import { toast } from 'react-hot-toast';
import { schemaService } from '../services/schemaService';
import { useAppStore } from '../store/useAppStore';
import { downloadCsv } from '../utils/csvExport';

export default function DatabaseExplorer() {
  const { activeConnection, currentUser } = useAppStore();
  const canAnalyze = (currentUser?.role || 'admin') !== 'viewer';
  const navigate = useNavigate();
  const [selectedTable, setSelectedTable] = useState(null);
  const [tableFilter, setTableFilter] = useState('');
  const queryClient = useQueryClient();

  const { data: schemaData, isLoading: loadingSchema } = useQuery({
    queryKey: ['schemaTables', activeConnection],
    queryFn: () => schemaService.getTables(activeConnection),
  });

  useEffect(() => {
    if (!schemaData || schemaData.length === 0) {
      setSelectedTable(null);
      return;
    }
    const stillExists = schemaData.some((t) => t.name === selectedTable);
    if (!selectedTable || !stillExists) {
      setSelectedTable(schemaData[0].name);
    }
  }, [schemaData, selectedTable]);

  const { data: tableData, isLoading: loadingData } = useQuery({
    queryKey: ['tableData', activeConnection, selectedTable],
    queryFn: () => schemaService.getTableData(selectedTable, activeConnection),
    enabled: !!selectedTable,
  });

  const indexSchemaMutation = useMutation({
    mutationFn: () => schemaService.indexSchema(activeConnection),
    onSuccess: (res) => {
      toast.success(`Indexed ${res?.tables_indexed ?? 0} table(s)/collection(s).`);
      queryClient.invalidateQueries({ queryKey: ['schemaTables', activeConnection] });
    },
    onError: (error) => {
      toast.error(`Failed to index schema: ${error.message}`);
    },
  });

  if (loadingSchema) {
    return (
      <div className="p-8 h-full bg-background flex items-center justify-center text-white animate-pulse">
        Loading database schema...
      </div>
    );
  }

  const filteredTables = (schemaData || []).filter((t) =>
    !tableFilter.trim() || t.name.toLowerCase().includes(tableFilter.trim().toLowerCase())
  );
  const activeTableMeta = schemaData?.find((t) => t.name === selectedTable);
  const pkSet = new Set(activeTableMeta?.primary_keys || []);
  const fkMap = new Map((activeTableMeta?.foreign_keys || []).map((fk) => [fk.column, fk.target]));

  return (
    <div className="flex h-full bg-background overflow-hidden">
      {/* Sidebar - Tables List */}
      <div className="w-[260px] shrink-0 border-r border-white/10 flex flex-col bg-surface/40 overflow-hidden">
        <div className="p-4 border-b border-white/10 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-white truncate">Tables ({schemaData?.length || 0})</h2>
            {canAnalyze && (
              <button
                onClick={() => indexSchemaMutation.mutate()}
                disabled={indexSchemaMutation.isPending}
                className="inline-flex items-center gap-1 px-2 py-1 rounded bg-accent/15 border border-accent/30 text-purple-200 hover:bg-accent/25 text-[11px] font-medium transition-colors shrink-0"
                title="Index Schema into Pinecone"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${indexSchemaMutation.isPending ? 'animate-spin' : ''}`} />
                <span>Index</span>
              </button>
            )}
          </div>
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-on-card absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={tableFilter}
              onChange={(e) => setTableFilter(e.target.value)}
              placeholder="Filter tables..."
              className="w-full bg-surface border border-white/10 rounded-lg pl-8 pr-2.5 py-1.5 text-xs text-white placeholder:text-on-card focus:border-primary focus:outline-none"
            />
          </div>
        </div>
        <div className="flex-1 p-2 space-y-1 overflow-y-auto font-mono text-xs">
          {!filteredTables.length && (
            <div className="p-4 font-sans text-xs text-on-card">
              No entities match &ldquo;{tableFilter || activeConnection}&rdquo;.
            </div>
          )}
          {filteredTables.map((table) => (
            <button
              key={table.name}
              onClick={() => setSelectedTable(table.name)}
              className={`w-full flex items-center justify-between gap-2 px-3 py-2 rounded-lg text-left transition-colors ${
                selectedTable === table.name
                  ? 'bg-primary/15 text-blue-100 border border-primary/30'
                  : 'text-on-surface hover:bg-white/5 border border-transparent'
              }`}
            >
              <span className="flex items-center gap-2 min-w-0">
                <Table className="w-3.5 h-3.5 text-primary shrink-0" />
                <span className="truncate">{table.name}</span>
              </span>
              <span className="text-on-card tabular-nums shrink-0">{table.columns?.length ?? 0}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Main Content */}
      <div className="flex-1 flex flex-col overflow-hidden">
        {selectedTable && activeTableMeta ? (
          <>
            <div className="px-6 py-5 border-b border-white/10 bg-surface/40 flex flex-wrap items-center justify-between gap-4">
              <div className="flex flex-wrap items-center gap-3">
                <h2 className="font-mono text-2xl font-semibold text-white">{selectedTable}</h2>
                <span className="px-2.5 py-0.5 rounded-full bg-surface border border-white/10 font-mono text-xs text-on-surface tabular-nums">
                  {activeTableMeta.columns?.length || 0} fields
                </span>
                <span className="px-2.5 py-0.5 rounded-full bg-success/15 border border-success/30 text-xs font-medium text-success">
                  {activeTableMeta.schema}
                </span>
              </div>
              {canAnalyze && (
                <button
                  onClick={() =>
                    navigate('/app', {
                      state: {
                        prefillPrompt: `Summarize key metrics and show top 10 rows from ${selectedTable}`,
                      },
                    })
                  }
                  className="px-3.5 py-2 rounded-lg bg-primary-hover hover:bg-primary text-white text-xs font-medium inline-flex items-center gap-1.5 transition-colors shrink-0"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  Ask AI about this table
                </button>
              )}
            </div>

            <div className="flex-1 overflow-auto p-6 space-y-6">
              <div className="glass-card overflow-hidden">
                <div className="px-4 py-3 border-b border-white/10 bg-surface flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                    <Columns className="w-4 h-4 text-accent" /> Schema Definition
                  </h3>
                  <span className="font-mono text-xs text-on-card">{activeConnection}</span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-sm border-collapse">
                    <thead className="bg-surface/60 border-b border-white/10 text-xs text-on-card">
                      <tr>
                        <th className="px-4 py-2.5 font-medium">Field Name</th>
                        <th className="px-4 py-2.5 font-medium">Data Type</th>
                        <th className="px-4 py-2.5 font-medium">Keys &amp; Samples</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/5">
                      {activeTableMeta.columns?.map((col, idx) => (
                        <tr key={idx} className="hover:bg-white/[0.03]">
                          <td className="px-4 py-2.5 text-white font-mono text-xs">{col.name}</td>
                          <td className="px-4 py-2.5 text-primary font-mono text-xs">{col.type}</td>
                          <td className="px-4 py-2.5 text-xs">
                            <div className="flex flex-wrap items-center gap-1.5">
                              {pkSet.has(col.name) && (
                                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-warning/15 border border-warning/30 font-mono text-warning">
                                  <Key className="w-3 h-3" /> PK
                                </span>
                              )}
                              {fkMap.has(col.name) && (
                                <span className="inline-flex items-center px-2 py-0.5 rounded bg-accent/15 border border-accent/30 font-mono text-purple-200">
                                  FK → {fkMap.get(col.name)}
                                </span>
                              )}
                              {col.samples?.slice(0, 3).map((sample, sIdx) => (
                                <span
                                  key={sIdx}
                                  className="px-2 py-0.5 rounded-full bg-surface border border-white/10 font-mono text-[11px] text-on-surface"
                                >
                                  {String(sample)}
                                </span>
                              ))}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="glass-card overflow-hidden">
                <div className="px-4 py-3 border-b border-white/10 bg-surface flex justify-between items-center">
                  <div className="flex items-center gap-2">
                    <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                      <Eye className="w-4 h-4 text-success" /> Data Preview
                    </h3>
                    <span className="font-mono text-xs text-on-card">LIMIT 50</span>
                  </div>
                  {tableData?.rows?.length > 0 && (
                    <button
                      onClick={() => downloadCsv(selectedTable, tableData.columns, tableData.rows)}
                      className="inline-flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-surface-high hover:bg-outline border border-white/10 text-white transition-colors"
                    >
                      <Download className="w-3.5 h-3.5" />
                      Export CSV
                    </button>
                  )}
                </div>
                {loadingData ? (
                  <div className="p-8 text-center text-on-card text-sm">Loading data...</div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left font-mono text-xs whitespace-nowrap border-collapse">
                      <thead className="bg-surface/60 border-b border-white/10 text-on-card">
                        <tr>
                          {tableData?.columns?.map((col, i) => (
                            <th key={i} className="px-4 py-2.5 font-medium">
                              {col}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/5">
                        {tableData?.rows?.map((row, idx) => (
                          <tr key={idx} className="hover:bg-white/[0.03]">
                            {tableData?.columns?.map((col, i) => (
                              <td key={i} className="px-4 py-2.5 text-on-surface truncate max-w-xs tabular-nums">
                                {row[col] === null || row[col] === undefined ? '—' : String(row[col])}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {!tableData?.rows?.length && (
                      <div className="p-8 text-center font-sans text-sm text-on-card">No data found.</div>
                    )}
                  </div>
                )}
              </div>
            </div>
          </>
        ) : (
          <div className="flex-1 flex items-center justify-center text-on-card text-sm">
            Select a table or collection to inspect its schema and preview data.
          </div>
        )}
      </div>
    </div>
  );
}
