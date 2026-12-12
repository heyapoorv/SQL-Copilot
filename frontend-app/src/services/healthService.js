import { apiClient } from './api';

export const healthService = {
  checkHealth: () => {
    return apiClient.get('/health');
  }
};
