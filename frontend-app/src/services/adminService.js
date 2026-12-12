import { apiClient } from './api';

export const adminService = {
  getWorkspaceAuditLogs: ({ action, userEmail, limit = 100 } = {}) =>
    apiClient.get('/admin/audit', {
      params: {
        ...(action ? { action } : {}),
        ...(userEmail ? { user_email: userEmail } : {}),
        limit,
      },
    }),
  getPlatformOverview: () => apiClient.get('/admin/overview'),
  listPlatformUsers: () => apiClient.get('/admin/users'),
  getGlobalAuditLogs: ({ action, userEmail, limit = 150 } = {}) =>
    apiClient.get('/admin/audit/global', {
      params: {
        ...(action ? { action } : {}),
        ...(userEmail ? { user_email: userEmail } : {}),
        limit,
      },
    }),
};
