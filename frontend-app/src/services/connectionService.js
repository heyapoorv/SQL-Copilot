import { apiClient } from './api';

export const connectionService = {
  listConnections: () => {
    return apiClient.get('/connections');
  },

  testConnection: (connection_url) => {
    return apiClient.post('/connections/test', { connection_url });
  },

  createConnection: (payload) => {
    return apiClient.post('/connections', payload);
  },

  uploadDataset: (file, name) => {
    const formData = new FormData();
    formData.append('file', file);
    if (name) formData.append('name', name);
    return apiClient.post('/connections/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 60000,
    });
  },

  updateConnection: (connectionId, payload) => {
    return apiClient.patch(`/connections/${encodeURIComponent(connectionId)}`, payload);
  },

  deleteConnection: (connectionId) => {
    return apiClient.delete(`/connections/${encodeURIComponent(connectionId)}`);
  },
};
