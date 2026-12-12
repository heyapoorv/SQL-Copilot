export const dashboardData = {
  metrics: [
    { title: "Total Queries", val: "1,245", color: "text-primary" },
    { title: "Avg Response Time", val: "2.4s", color: "text-warning" },
    { title: "SQL Accuracy", val: "96%", color: "text-accent" },
    { title: "Successful Executions", val: "98%", color: "text-success" },
  ],
  queryVolume: [
    { name: 'Mon', queries: 400 },
    { name: 'Tue', queries: 300 },
    { name: 'Wed', queries: 550 },
    { name: 'Thu', queries: 200 },
    { name: 'Fri', queries: 700 },
    { name: 'Sat', queries: 150 },
    { name: 'Sun', queries: 900 },
  ],
  usedTables: [
    { name: 'customers', queries: 450 },
    { name: 'orders', queries: 380 },
    { name: 'products', queries: 290 },
    { name: 'invoices', queries: 125 },
  ]
};

export const workflowData = {
  activeWorkflows: [
    { id: "wf-101", intent: "analytics", status: "Running", time: "1.2s", current_node: "SQLGeneratorNode" },
    { id: "wf-102", intent: "schema_lookup", status: "Completed", time: "0.8s", current_node: "END" },
    { id: "wf-103", intent: "analytics", status: "Failed", time: "3.5s", current_node: "ExecutorNode" },
  ],
  agentPerformance: [
    { agent: "PlannerAgent", avgLatencyMs: 120, successRate: 99 },
    { agent: "SchemaAgent", avgLatencyMs: 45, successRate: 100 },
    { agent: "SQLGenerator", avgLatencyMs: 850, successRate: 92 },
    { agent: "ValidatorAgent", avgLatencyMs: 30, successRate: 98 },
    { agent: "RepairAgent", avgLatencyMs: 900, successRate: 75 },
    { agent: "ExecutorAgent", avgLatencyMs: 250, successRate: 95 },
  ]
};
