import axios from 'axios';
import { toast } from 'react-hot-toast';

export const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';

let unauthorizedHandler = null;

export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = fn;
}

export function getAuthToken() {
  try {
    return localStorage.getItem('copilot_auth_token') || import.meta.env.VITE_API_AUTH_TOKEN || '';
  } catch {
    return import.meta.env.VITE_API_AUTH_TOKEN || '';
  }
}

export function getAuthHeaders() {
  const token = getAuthToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 30000,
});

apiClient.interceptors.request.use(
  (config) => {
    const token = getAuthToken();
    if (token) {
      config.headers = config.headers || {};
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

apiClient.interceptors.response.use(
  (response) => response.data,
  (error) => {
    if (error.response) {
      const status = error.response.status;
      const reqUrl = error.config?.url || '';
      const isAuthAttempt = reqUrl.includes('/auth/login') || reqUrl.includes('/auth/register');

      if (status === 401 && !isAuthAttempt) {
        if (unauthorizedHandler) {
          unauthorizedHandler();
        }
      }

      const msg = error.response.data?.detail || error.response.data?.error || error.message;
      toast.error(`Error: ${msg}`);
    } else if (error.request) {
      toast.error('Network error. Please check your connection.');
    } else {
      toast.error(`Error: ${error.message}`);
    }
    return Promise.reject(error);
  }
);
