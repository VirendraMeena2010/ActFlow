const TOKEN_KEY = 'actflow_token'
const SESSION_KEY = 'actflow_session_id'
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '/api/v1'

export class ApiRequestError extends Error {
  status: number
  detail: string

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiRequestError'
    this.status = status
    this.detail = detail
  }
}

function authHeaders(): HeadersInit {
  const token = localStorage.getItem(TOKEN_KEY)
  return token ? { Authorization: `Bearer ${token}` } : {}
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken()
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        ...authHeaders(),
        ...(init.headers ?? {}),
      },
    })
  } catch (error) {
    if (init.signal?.aborted) throw error
    throw new ApiRequestError(0, 'Network error. Check that the ActFlow API is reachable.')
  }

  if (!response.ok) {
    if (response.status === 401 && token && token === getToken() && !/^\/auth\/(login|register)/.test(path)) {
      window.dispatchEvent(new Event('actflow:unauthorized'))
    }
    let detail = `Request failed (${response.status})`
    try {
      const body = (await response.json()) as { detail?: string | { msg?: string }[] | { message?: string; code?: string } }
      if (typeof body.detail === 'string') detail = body.detail
      else if (Array.isArray(body.detail) && body.detail[0]?.msg) detail = body.detail[0].msg
      else if (body.detail && !Array.isArray(body.detail) && typeof body.detail === 'object' && body.detail.message) {
        detail = body.detail.code ? `${body.detail.message} (${body.detail.code})` : body.detail.message
      }
    } catch {
      /* ignore parse errors */
    }
    throw new ApiRequestError(response.status, detail)
  }

  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(SESSION_KEY, crypto.randomUUID())
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(SESSION_KEY)
  sessionStorage.removeItem('actflow_oauth_pending')
}

export function getSessionId(): string | null {
  if (!getToken()) return null
  const existing = localStorage.getItem(SESSION_KEY)
  if (existing) return existing
  const id = crypto.randomUUID()
  localStorage.setItem(SESSION_KEY, id)
  return id
}

export function getApiBaseUrl(): string {
  return API_BASE_URL
}
