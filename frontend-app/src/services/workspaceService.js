import { apiClient } from './api';

export const workspaceService = {
  listWorkspaces: () => apiClient.get('/workspaces'),
  createWorkspace: (payload) => apiClient.post('/workspaces', payload),
  renameWorkspace: (workspaceId, payload) =>
    apiClient.patch(`/workspaces/${encodeURIComponent(workspaceId)}`, payload),
  switchWorkspace: (workspaceId) =>
    apiClient.post(`/workspaces/${encodeURIComponent(workspaceId)}/switch`),
  listMembers: (workspaceId) =>
    apiClient.get(`/workspaces/${encodeURIComponent(workspaceId)}/members`),
  inviteMember: (workspaceId, payload) =>
    apiClient.post(`/workspaces/${encodeURIComponent(workspaceId)}/members`, payload),
};
