import { apiClient } from './api';

export const rulesService = {
  listRules: (connectionId) =>
    apiClient.get('/rules', { params: connectionId ? { connection_id: connectionId } : {} }),
  createRule: (payload) => apiClient.post('/rules', payload),
  deleteRule: (ruleId) => apiClient.delete(`/rules/${encodeURIComponent(ruleId)}`),
};
