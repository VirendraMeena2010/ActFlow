import { createContext, useContext } from 'react'
import type { AuthUser } from '../services/authClient'

export interface AuthState {
  user: AuthUser | null
  sessionId: string | null
  loading: boolean
  error: string | null
  retryRestore: () => void
  login: (email: string, password: string) => Promise<void>
  register: (email: string, password: string, displayName: string) => Promise<void>
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>
  logout: () => void
}

export const AuthContext = createContext<AuthState | undefined>(undefined)

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
