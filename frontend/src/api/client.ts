import axios, { InternalAxiosRequestConfig } from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api';

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 10000,
});

// Attach JWT token from localStorage if present
apiClient.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = localStorage.getItem('medfind_token');
  if (token && config.headers) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Clear stale auth state if backend rejects a stored token with 401
apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const requestUrl = error?.config?.url || '';
    const isAuthEndpoint = requestUrl.includes('/auth/login') || requestUrl.includes('/auth/register');
    if (error?.response?.status === 401 && !isAuthEndpoint && localStorage.getItem('medfind_token')) {
      localStorage.removeItem('medfind_token');
      localStorage.removeItem('medfind_user');
      localStorage.removeItem('medfind_role');
      window.dispatchEvent(new CustomEvent('medfind:unauthorized'));
    }
    return Promise.reject(error);
  }
);
