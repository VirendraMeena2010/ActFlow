import { describe, it, expect, beforeEach, vi } from 'vitest'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { AuthProvider } from '../state/authProvider'
import { useAuth, type AuthState } from '../state/authContext'
import { deferred } from '../test/memoryFixtures'


function TestConsumer() {
  const { user, login, register, logout, loading } = useAuth()
  if (loading) return <p>loading</p>
  return (
    <div>
      <p>{user ? user.email : 'anon'}</p>
      <button onClick={() => { login('a@x.com', 'secret').catch(() => {}) }}>login</button>
      <button onClick={() => { register('b@x.com', 'secret', 'B').catch(() => {}) }}>register</button>
      <button onClick={logout}>logout</button>
    </div>
  )
}

let observed: AuthState
function RaceConsumer() {
  observed = useAuth()
  return <><p>{observed.user?.email ?? 'anon'}</p><p role="status">{observed.loading ? 'loading' : 'ready'}</p>{observed.error ? <p role="alert">{observed.error}</p> : null}<button onClick={observed.logout}>logout</button><button onClick={observed.retryRestore}>retry restoration</button></>
}

describe('AuthContext', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.restoreAllMocks()
  })

  it('starts unauthenticated', async () => {
    render(<MemoryRouter><AuthProvider><TestConsumer /></AuthProvider></MemoryRouter>)
    await waitFor(() => expect(screen.getByText('anon')).toBeInTheDocument())
  })

  it('restores session from token', async () => {
    localStorage.setItem('actflow_token', 'tok')
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ id: '1', email: 'a@x.com', display_name: 'A' }), { status: 200 }))
    render(<MemoryRouter><AuthProvider><TestConsumer /></AuthProvider></MemoryRouter>)
    await waitFor(() => expect(screen.getByText('a@x.com')).toBeInTheDocument())
  })

  it('handles invalid token', async () => {
    localStorage.setItem('actflow_token', 'bad')
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'invalid' }), { status: 401 }))
    render(<MemoryRouter><AuthProvider><TestConsumer /></AuthProvider></MemoryRouter>)
    await waitFor(() => expect(screen.getByText('anon')).toBeInTheDocument())
    expect(localStorage.getItem('actflow_token')).toBeNull()
  })

  it('login success', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(JSON.stringify({ access_token: 'tok' }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: '1', email: 'a@x.com', display_name: 'A' }), { status: 200 }))
    render(<MemoryRouter><AuthProvider><TestConsumer /></AuthProvider></MemoryRouter>)
    await waitFor(() => expect(screen.getByText('anon')).toBeInTheDocument())
    await userEvent.click(screen.getByText('login'))
    await waitFor(() => expect(screen.getByText('a@x.com')).toBeInTheDocument())
  })

  it('login invalid credentials', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'invalid credentials' }), { status: 401 }))
    render(<MemoryRouter><AuthProvider><TestConsumer /></AuthProvider></MemoryRouter>)
    await waitFor(() => expect(screen.getByText('anon')).toBeInTheDocument())
    await userEvent.click(screen.getByText('login'))
    await waitFor(() => expect(screen.getByText('anon')).toBeInTheDocument())
  })

  it('login network failure', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new Error('network'))
    render(<MemoryRouter><AuthProvider><TestConsumer /></AuthProvider></MemoryRouter>)
    await waitFor(() => expect(screen.getByText('anon')).toBeInTheDocument())
    await userEvent.click(screen.getByText('login')).catch(() => {})
    await waitFor(() => expect(screen.getByText('anon')).toBeInTheDocument())
  })

  it('register success', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(JSON.stringify({ access_token: 'tok' }), { status: 201 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: '2', email: 'b@x.com', display_name: 'B' }), { status: 200 }))
    render(<MemoryRouter><AuthProvider><TestConsumer /></AuthProvider></MemoryRouter>)
    await waitFor(() => expect(screen.getByText('anon')).toBeInTheDocument())
    await userEvent.click(screen.getByText('register'))
    await waitFor(() => expect(screen.getByText('b@x.com')).toBeInTheDocument())
  })

  it('register validation error', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'email already registered' }), { status: 409 }))
    render(<MemoryRouter><AuthProvider><TestConsumer /></AuthProvider></MemoryRouter>)
    await waitFor(() => expect(screen.getByText('anon')).toBeInTheDocument())
    await userEvent.click(screen.getByText('register')).catch(() => {})
    await waitFor(() => expect(screen.getByText('anon')).toBeInTheDocument())
  })

  it('logout clears state', async () => {
    localStorage.setItem('actflow_token', 'tok')
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ id: '1', email: 'a@x.com', display_name: 'A' }), { status: 200 }))
    render(<MemoryRouter><AuthProvider><TestConsumer /></AuthProvider></MemoryRouter>)
    await waitFor(() => expect(screen.getByText('a@x.com')).toBeInTheDocument())
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(null, { status: 204 }))
    await userEvent.click(screen.getByText('logout'))
    await waitFor(() => expect(screen.getByText('anon')).toBeInTheDocument())
    expect(localStorage.getItem('actflow_token')).toBeNull()
  })

  it('keeps the persisted token on transient restore failure and retries only by explicit request', async () => {
    localStorage.setItem('actflow_token', 'synthetic-token')
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('offline')).mockResolvedValueOnce(new Response(JSON.stringify({ id: 'u1', email: 'restored@example.test', display_name: 'User' })))
    render(<AuthProvider><RaceConsumer /></AuthProvider>)
    expect(await screen.findByRole('alert')).toHaveTextContent('Retry')
    expect(localStorage.getItem('actflow_token')).toBe('synthetic-token')
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    await userEvent.click(screen.getByRole('button', { name: 'retry restoration' }))
    await screen.findByText('restored@example.test')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('does not restore an old pending session after logout', async () => {
    localStorage.setItem('actflow_token', 'old-synthetic-token')
    const pending = deferred<Response>()
    vi.spyOn(globalThis, 'fetch').mockReturnValueOnce(pending.promise).mockResolvedValueOnce(new Response(null, { status: 204 }))
    render(<AuthProvider><RaceConsumer /></AuthProvider>)
    await userEvent.click(screen.getByRole('button', { name: 'logout' }))
    await act(async () => pending.resolve(new Response(JSON.stringify({ id: 'old', email: 'old@example.test', display_name: 'Old' }))))
    expect(observed.user).toBeNull(); expect(observed.loading).toBe(false); expect(localStorage.getItem('actflow_token')).toBeNull()
    expect(screen.queryByText('old@example.test')).not.toBeInTheDocument()
  })

  it('does not persist a delayed login result after a logout generation', async () => {
    const pending = deferred<Response>()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockReturnValueOnce(pending.promise)
    render(<AuthProvider><RaceConsumer /></AuthProvider>)
    let login!: Promise<void>
    act(() => { login = observed.login('employee@example.test', 'legacy') })
    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(1))
    await userEvent.click(screen.getByRole('button', { name: 'logout' }))
    await act(async () => { pending.resolve(new Response(JSON.stringify({ access_token: 'late-synthetic-token' }))); await login })
    expect(observed.user).toBeNull(); expect(localStorage.getItem('actflow_token')).toBeNull(); expect(fetchSpy).toHaveBeenCalledTimes(1)
  })

  it('ignores the first overlapping login result when a newer login completed', async () => {
    const first = deferred<Response>()
    const second = deferred<Response>()
    vi.spyOn(globalThis, 'fetch').mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise).mockResolvedValueOnce(new Response(JSON.stringify({ id: 'u2', email: 'second@example.test', display_name: 'Second' })))
    render(<AuthProvider><RaceConsumer /></AuthProvider>)
    let firstLogin!: Promise<void>
    act(() => { firstLogin = observed.login('first@example.test', 'legacy') })
    await act(async () => Promise.resolve())
    let secondLogin!: Promise<void>
    act(() => { secondLogin = observed.login('second@example.test', 'legacy') })
    await act(async () => { second.resolve(new Response(JSON.stringify({ access_token: 'second-synthetic-token' }))); await secondLogin })
    await act(async () => { first.resolve(new Response(JSON.stringify({ access_token: 'first-synthetic-token' }))); await firstLogin })
    expect(observed.user?.id).toBe('u2'); expect(localStorage.getItem('actflow_token')).toBe('second-synthetic-token')
  })

  it('waits for authenticated server revocation before issuing a new login', async () => {
    localStorage.setItem('actflow_token', 'old-synthetic-token')
    const revocation = deferred<Response>()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ id: 'u1', email: 'old@example.test', display_name: 'Old' }))).mockReturnValueOnce(revocation.promise).mockResolvedValueOnce(new Response(JSON.stringify({ access_token: 'new-synthetic-token' }))).mockResolvedValueOnce(new Response(JSON.stringify({ id: 'u2', email: 'new@example.test', display_name: 'New' })))
    render(<AuthProvider><RaceConsumer /></AuthProvider>)
    await screen.findByText('old@example.test')
    await userEvent.click(screen.getByRole('button', { name: 'logout' }))
    let login!: Promise<void>
    act(() => { login = observed.login('new@example.test', 'legacy') })
    expect(fetchSpy).toHaveBeenCalledTimes(2)
    expect(fetchSpy.mock.calls[1][1]?.headers).toMatchObject({ Authorization: 'Bearer old-synthetic-token' })
    await act(async () => { revocation.resolve(new Response(null, { status: 204 })); await login })
    expect(observed.user?.id).toBe('u2'); expect(fetchSpy).toHaveBeenCalledTimes(4)
  })

  it('clears pending OAuth binding and local session on an authenticated401', async () => {
    localStorage.setItem('actflow_token', 'synthetic-token')
    sessionStorage.setItem('actflow_oauth_pending', 'synthetic-pending')
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ id: 'u1', email: 'user@example.test', display_name: 'User' })))
    render(<AuthProvider><RaceConsumer /></AuthProvider>)
    await screen.findByText('user@example.test')
    act(() => window.dispatchEvent(new Event('actflow:unauthorized')))
    expect(observed.user).toBeNull(); expect(observed.sessionId).toBeNull(); expect(sessionStorage.getItem('actflow_oauth_pending')).toBeNull()
  })

  it('keeps the pending revocation barrier after repeated local logout calls', async () => {
    localStorage.setItem('actflow_token', 'old-synthetic-token')
    const revocation = deferred<Response>()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ id: 'u1', email: 'old@example.test', display_name: 'Old' }))).mockReturnValueOnce(revocation.promise).mockResolvedValueOnce(new Response(JSON.stringify({ access_token: 'new-synthetic-token' }))).mockResolvedValueOnce(new Response(JSON.stringify({ id: 'u2', email: 'new@example.test', display_name: 'New' })))
    render(<AuthProvider><RaceConsumer /></AuthProvider>)
    await screen.findByText('old@example.test')
    act(() => { observed.logout(); observed.logout() })
    let login!: Promise<void>
    act(() => { login = observed.login('new@example.test', 'legacy') })
    await act(async () => Promise.resolve())
    expect(fetchSpy).toHaveBeenCalledTimes(2)
    await act(async () => { revocation.resolve(new Response(null, { status: 204 })); await login })
    expect(observed.user?.id).toBe('u2')
  })
})
