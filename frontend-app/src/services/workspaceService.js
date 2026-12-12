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
  updateMemberRole: (workspaceId, memberUserId, payload) =>
    apiClient.patch(
      `/workspaces/${encodeURIComponent(workspaceId)}/members/${encodeURIComponent(memberUserId)}`,
      payload
    ),
  removeMember: (workspaceId, memberUserId) =>
    apiClient.delete(
      `/workspaces/${encodeURIComponent(workspaceId)}/members/${encodeURIComponent(memberUserId)}`
    ),
  revokeInvite: (workspaceId, inviteId) =>
    apiClient.delete(
      `/workspaces/${encodeURIComponent(workspaceId)}/invites/${encodeURIComponent(inviteId)}`
    ),
  listMyInvites: () => apiClient.get('/workspaces/invites/mine'),
  acceptInvite: (inviteId) =>
    apiClient.post(`/workspaces/invites/${encodeURIComponent(inviteId)}/accept`),
  declineInvite: (inviteId) =>
    apiClient.post(`/workspaces/invites/${encodeURIComponent(inviteId)}/decline`),
};
