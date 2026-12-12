import { apiClient } from './api';

export const schemaService = {
  getTables: (connectionId = 'default') => {
    return apiClient.get('/schema/tables', { params: { connection_id: connectionId } });
  },

  getTableData: (tableName, connectionId = 'default', limit = 50) => {
    return apiClient.get(`/schema/data/${encodeURIComponent(tableName)}`, {
      params: { connection_id: connectionId, limit },
    });
  },

  indexSchema: (connectionId = 'default') => {
    return apiClient.post('/index-schema', null, { params: { connection_id: connectionId } });
  },

  getIndexStatus: (connectionId = 'default') => {
    return apiClient.get('/index-status', { params: { connection_id: connectionId } });
  },
};
