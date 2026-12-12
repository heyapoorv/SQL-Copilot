import { apiClient } from './api';

export const queryService = {
  getDashboardMetrics: () => {
    return apiClient.get('/analytics/dashboard');
  },

  getWorkflowStatus: () => {
    return apiClient.get('/analytics/workflow');
  },
};
