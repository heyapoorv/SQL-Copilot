import { apiClient } from './api';

export const historyService = {
  getAllHistory: () => {
    return apiClient.get('/history/all');
  },

  getConversationHistory: (conversationId) => {
    return apiClient.get(`/history/${encodeURIComponent(conversationId)}`);
  },

  deleteConversation: (conversationId) => {
    return apiClient.delete(`/history/${encodeURIComponent(conversationId)}`);
  },
};
