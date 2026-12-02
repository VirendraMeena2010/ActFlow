import { apiRequest, clearToken, getToken, setToken } from './api'

export interface AuthUser { id: string; email: string; display_name: string; must_change_password: boolean }
export type { ApiRequestError } from './api'

export { getToken, setToken, clearToken }

export const authApi = {
  register: (email: string, password: string, display_name: string) =>
    apiRequest<{ access_token: string }>('/auth/register', {
      method: 'POST',
      body: JSON.stringify({ email, password, display_name }),
    }),
  login: (email: string, password: string) =>
    apiRequest<{ access_token: string }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  me: (signal?: AbortSignal) => apiRequest<AuthUser>('/auth/me', { signal }),
  logout: () => apiRequest<void>('/auth/logout', { method: 'POST' }),
  changePassword: (currentPassword: string, newPassword: string) =>
    apiRequest<{ access_token: string }>('/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    }),
}
