import { useEffect, useRef, useState } from 'react'
import { authApi, clearToken, getToken, setToken, type AuthUser } from '../services/authClient'
import { ApiRequestError, getSessionId } from '../services/api'
import { AuthContext, type AuthState } from './authContext'

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [loading, setLoading] = useState(!!getToken())
  const [error, setError] = useState<string | null>(null)
  const [sessionId, setSessionId] = useState(getSessionId)
  const [restore, setRestore] = useState(0)
  const generation = useRef(0)
  const logoutRequest = useRef<Promise<void> | null>(null)

  useEffect(() => {
    const token = getToken()
    const current = ++generation.current
    const controller = new AbortController()
    if (!token) { setLoading(false); return }
    setLoading(true)
    setError(null)
    authApi.me(controller.signal).then((restored) => {
      if (controller.signal.aborted || current !== generation.current || token !== getToken()) return
      setUser(restored)
      setSessionId(getSessionId())
    }).catch((err) => {
      if (controller.signal.aborted || current !== generation.current || token !== getToken()) return
      if (err instanceof ApiRequestError && [401, 403].includes(err.status)) {
        clearToken()
        setSessionId(null)
      } else {
        setError('Unable to restore your session. Retry when the API is available, or sign out locally.')
      }
      setUser(null)
    }).finally(() => {
      if (!controller.signal.aborted && current === generation.current) setLoading(false)
    })
    return () => controller.abort()
  }, [restore])

  useEffect(() => {
    function expire() {
      generation.current += 1
      clearToken()
      setUser(null)
      setSessionId(null)
      setLoading(false)
      setError(null)
    }
    function changed(event: StorageEvent) {
      if (event.key === 'actflow_token') {
        generation.current += 1
        setUser(null); setSessionId(getSessionId()); setError(null); setLoading(!!getToken())
        setRestore((value) => value + 1)
      }
    }
    window.addEventListener('actflow:unauthorized', expire)
    window.addEventListener('storage', changed)
    return () => {
      generation.current += 1
      window.removeEventListener('actflow:unauthorized', expire)
      window.removeEventListener('storage', changed)
    }
  }, [])

  async function authenticate(request: () => Promise<{ access_token: string; must_change_password?: boolean }>) {
    const current = ++generation.current
    let issuedToken = false
    setLoading(true)
    setError(null)
    setUser(null)
    try {
      // A delayed revocation must finish before issuing a new login session.
      await logoutRequest.current
      if (current !== generation.current) return
      const { access_token, must_change_password } = await request()
      if (current !== generation.current) return
      setToken(access_token)
      issuedToken = true
      setSessionId(getSessionId())
      const restored = await authApi.me()
      if (current === generation.current && access_token === getToken()) setUser({ ...restored, must_change_password: must_change_password ?? restored.must_change_password })
    } catch (err) {
      if (current !== generation.current) return
      if (getToken() && !(err instanceof ApiRequestError && [401, 403].includes(err.status))) {
        setError(issuedToken ? 'Sign-in succeeded but session restoration failed. Retry session restoration without signing in again.' : 'Sign-in did not complete. Retry restoration of the existing session, or sign out locally.')
      } else {
        clearToken()
        setSessionId(null)
      }
      throw err
    } finally {
      if (current === generation.current) setLoading(false)
    }
  }

  const login = async (email: string, password: string) => {
    await authenticate(() => authApi.login(email, password))
  }

  const register = async (email: string, password: string, display_name: string) => {
    await authenticate(() => authApi.register(email, password, display_name))
  }

  const changePassword = async (currentPassword: string, newPassword: string) => {
    await authenticate(() => authApi.changePassword(currentPassword, newPassword))
  }

  const logout = () => {
    const current = ++generation.current
    const revocation = getToken() ? authApi.logout() : Promise.resolve()
    clearToken()
    setUser(null)
    setSessionId(null)
    setLoading(false)
    setError(null)
    const pending = Promise.allSettled([logoutRequest.current, revocation]).then((results) => {
      if (results.some((result) => result.status === 'rejected')) throw new Error('Session revocation unavailable')
    }).catch(() => {
      if (current === generation.current) setError('Signed out locally. The API could not confirm server session revocation.')
    }).finally(() => { if (logoutRequest.current === pending) logoutRequest.current = null })
    logoutRequest.current = pending
  }

  const value: AuthState = { user, sessionId, loading, error, retryRestore: () => setRestore((value) => value + 1), login, register, changePassword, logout }
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
