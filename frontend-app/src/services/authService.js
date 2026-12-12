import { apiClient } from './api';

export const authService = {
  login: (payload) => apiClient.post('/auth/login', payload),
  register: (payload) => apiClient.post('/auth/register', payload),
  getMe: () => apiClient.get('/auth/me'),
};
