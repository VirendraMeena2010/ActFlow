import { act, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { AuthContext } from '../state/authContext'
import { deferred, memoryAuthState } from '../test/memoryFixtures'
import { LoginPage } from './LoginPage'
import { RegisterPage } from './RegisterPage'

function renderForm(kind: 'login' | 'register', auth = memoryAuthState({ user: null }), returnTo = '/start') {
  return render(<MemoryRouter initialEntries={[{ pathname: `/${kind}`, state: { returnTo } }]}><AuthContext.Provider value={auth}><Routes><Route path="/" element={<div>public landing</div>} /><Route path="/login" element={<LoginPage />} /><Route path="/register" element={<RegisterPage />} /><Route path="/start" element={<div>role-aware landing</div>} /><Route path="/invitations/accept" element={<InvitationContinuation />} /></Routes></AuthContext.Provider></MemoryRouter>)
}

function InvitationContinuation() {
  const { search } = useLocation()
  return <div><span>invitation continuation</span><output aria-label="Invitation query">{search}</output></div>
}

describe('Accessible authentication forms', () => {
  it('labels login controls, accepts legacy short passwords, and lands through server role resolution', async () => {
    const login = vi.fn().mockResolvedValue(undefined)
    renderForm('login', memoryAuthState({ user: null, login }))
    expect(screen.getByLabelText('Email')).toHaveAttribute('autocomplete', 'username')
    expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'current-password')
    await userEvent.type(screen.getByLabelText('Email'), 'employee@example.test')
    await userEvent.type(screen.getByLabelText('Password'), 'legacy')
    await userEvent.click(screen.getByRole('button', { name: 'Sign In' }))
    expect(login).toHaveBeenCalledWith('employee@example.test', 'legacy')
    expect(await screen.findByText('role-aware landing')).toBeInTheDocument()
  })

  it('preserves invitation continuation without honoring arbitrary or external login destinations', async () => {
    const login = vi.fn().mockResolvedValue(undefined)
    renderForm('login', memoryAuthState({ user: null, login }), '/invitations/accept?token=synthetic-invitation')
    await userEvent.type(screen.getByLabelText('Email'), 'invited@example.test')
    await userEvent.type(screen.getByLabelText('Password'), 'legacy')
    await userEvent.click(screen.getByRole('button', { name: 'Sign In' }))
    expect(await screen.findByText('invitation continuation')).toBeInTheDocument()
    expect(screen.getByLabelText('Invitation query')).toHaveTextContent('?token=synthetic-invitation')
  })

  it.each(['short', '\u20ac'.repeat(30)])('rejects invalid registration character/UTF8 byte lengths without requesting signup', async (password) => {
    const register = vi.fn()
    renderForm('register', memoryAuthState({ user: null, register }))
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'new@example.test' } })
    fireEvent.change(screen.getByLabelText('Display name'), { target: { value: 'New' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: password } })
    await act(async () => fireEvent.submit(screen.getByRole('form', { name: 'Register account' })))
    expect(screen.getByRole('alert')).toHaveTextContent('at least 12 characters and at most 72 UTF-8 bytes')
    expect(register).not.toHaveBeenCalled()
  })

  it('registers a fresh identity without claiming either environment before onboarding', async () => {
    const register = vi.fn().mockResolvedValue(undefined)
    renderForm('register', memoryAuthState({ user: null, register }))
    await userEvent.type(screen.getByLabelText('Email'), 'new@example.test')
    await userEvent.type(screen.getByLabelText('Display name'), 'New')
    await userEvent.type(screen.getByLabelText('Password'), 'twelve-chars-long')
    await userEvent.click(screen.getByRole('button', { name: 'Create Account' }))
    expect(register).toHaveBeenCalledWith('new@example.test', 'twelve-chars-long', 'New')
    expect(await screen.findByText('role-aware landing')).toBeInTheDocument()
  })

  it.each(['login', 'register'] as const)('toggles %s password visibility without modifying its value or autocomplete semantics', async (kind) => {
    renderForm(kind)
    const password = screen.getByLabelText('Password')
    await userEvent.type(password, 'twelve-chars-long')
    expect(password).toHaveAttribute('type', 'password')
    expect(password).toHaveAttribute('autocomplete', kind === 'login' ? 'current-password' : 'new-password')
    const show = screen.getByRole('button', { name: 'Show password' })
    expect(show).toHaveAttribute('aria-controls', password.id)
    await userEvent.click(show)
    expect(password).toHaveAttribute('type', 'text')
    expect(password).toHaveValue('twelve-chars-long')
    expect(screen.getByRole('button', { name: 'Hide password' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(screen.getByRole('button', { name: 'Hide password' }))
    expect(password).toHaveAttribute('type', 'password')
    expect(password).toHaveValue('twelve-chars-long')
  })

  it.each(['login', 'register'] as const)('keeps %s submission single-flight and disables credentials while waiting', async (kind) => {
    const pending = deferred<void>()
    const authenticate = vi.fn().mockReturnValue(pending.promise)
    renderForm(kind, memoryAuthState({ user: null, [kind]: authenticate }))
    await userEvent.type(screen.getByLabelText('Email'), 'user@example.test')
    if (kind === 'register') await userEvent.type(screen.getByLabelText('Display name'), 'User')
    await userEvent.type(screen.getByLabelText('Password'), 'twelve-chars-long')
    await userEvent.click(screen.getByRole('button', { name: kind === 'login' ? 'Sign In' : 'Create Account' }))

    const form = screen.getByRole('form', { name: kind === 'login' ? 'Sign in' : 'Register account' })
    expect(form).toHaveAttribute('aria-busy', 'true')
    expect(screen.getByRole('button', { name: kind === 'login' ? 'Signing in...' : 'Creating account...' })).toBeDisabled()
    expect(screen.getByLabelText('Email')).toBeDisabled()
    expect(screen.getByLabelText('Password')).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Show password' })).toBeDisabled()
    if (kind === 'register') expect(screen.getByLabelText('Display name')).toBeDisabled()
    fireEvent.submit(form)
    expect(authenticate).toHaveBeenCalledTimes(1)
    await act(async () => pending.reject(new Error('The API is temporarily unavailable.')))

    expect(screen.getByRole('alert')).toHaveTextContent('The API is temporarily unavailable.')
    expect(screen.getByLabelText('Email')).toHaveValue('user@example.test')
    expect(screen.getByLabelText('Password')).toHaveValue('twelve-chars-long')
    expect(screen.getByRole('button', { name: kind === 'login' ? 'Sign In' : 'Create Account' })).toBeEnabled()
    expect(form).toHaveAttribute('aria-busy', 'false')
  })

  it.each(['login', 'register'] as const)('announces existing session restoration and prevents %s requests while it is pending', (kind) => {
    const authenticate = vi.fn()
    renderForm(kind, memoryAuthState({ user: null, loading: true, [kind]: authenticate }))
    expect(screen.getByRole('button', { name: 'Restoring session...' })).toBeDisabled()
    expect(screen.getByLabelText('Email')).toBeDisabled()
    expect(screen.getByLabelText('Password')).toBeDisabled()
    fireEvent.submit(screen.getByRole('form', { name: kind === 'login' ? 'Sign in' : 'Register account' }))
    expect(authenticate).not.toHaveBeenCalled()
  })

  it.each(['login', 'register'] as const)('preserves supported restoration retry and local sign-out on %s', async (kind) => {
    localStorage.setItem('actflow_token', 'synthetic-restoration-token')
    const retryRestore = vi.fn()
    const logout = vi.fn()
    const authenticate = vi.fn()
    renderForm(kind, memoryAuthState({ user: null, error: 'Session restoration is temporarily unavailable.', retryRestore, logout, [kind]: authenticate }))
    expect(screen.getByRole('alert')).toHaveTextContent('Session restoration is temporarily unavailable.')
    await userEvent.click(screen.getByRole('button', { name: 'Retry session restoration' }))
    await userEvent.click(screen.getByRole('button', { name: 'Sign out locally' }))
    expect(retryRestore).toHaveBeenCalledTimes(1)
    expect(logout).toHaveBeenCalledTimes(1)
    expect(authenticate).not.toHaveBeenCalled()
  })

  it.each(['login', 'register'] as const)('retains invitation query parameters when switching from %s to the other auth page', async (kind) => {
    const authenticate = vi.fn().mockResolvedValue(undefined)
    renderForm(kind, memoryAuthState({ user: null, login: authenticate, register: authenticate }), '/invitations/accept?token=synthetic-invitation')
    await userEvent.click(screen.getByRole('link', { name: kind === 'login' ? 'Create Admin account' : 'Sign In' }))
    expect(screen.getByRole('heading', { name: kind === 'login' ? 'Create your Admin account' : 'Welcome back' })).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Email'), 'invited@example.test')
    if (kind === 'login') await userEvent.type(screen.getByLabelText('Display name'), 'Invited')
    await userEvent.type(screen.getByLabelText('Password'), 'twelve-chars-long')
    await userEvent.click(screen.getByRole('button', { name: kind === 'login' ? 'Create Account' : 'Sign In' }))
    expect(await screen.findByText('invitation continuation')).toBeInTheDocument()
    expect(screen.getByLabelText('Invitation query')).toHaveTextContent('?token=synthetic-invitation')
  })

  it.each(['https://example.test', '//example.test', '/admin', '/invitations/accept', '/invitations/accept-other?token=synthetic'])('does not honor unsupported return destination %s', async (returnTo) => {
    const login = vi.fn().mockResolvedValue(undefined)
    renderForm('login', memoryAuthState({ user: null, login }), returnTo)
    await userEvent.type(screen.getByLabelText('Email'), 'user@example.test')
    await userEvent.type(screen.getByLabelText('Password'), 'legacy')
    await userEvent.click(screen.getByRole('button', { name: 'Sign In' }))
    expect(await screen.findByText('role-aware landing')).toBeInTheDocument()
  })

  it('rejects over-limit login passwords without truncation or a request', async () => {
    const login = vi.fn()
    renderForm('login', memoryAuthState({ user: null, login }))
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'user@example.test' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: '\u20ac'.repeat(25) } })
    await act(async () => fireEvent.submit(screen.getByRole('form', { name: 'Sign in' })))
    expect(screen.getByRole('alert')).toHaveTextContent('Password must be at most 72 UTF-8 bytes.')
    expect(login).not.toHaveBeenCalled()
  })

  it.each(['login', 'register'] as const)('accepts the existing 72-byte password boundary on %s', async (kind) => {
    const authenticate = vi.fn().mockResolvedValue(undefined)
    renderForm(kind, memoryAuthState({ user: null, [kind]: authenticate }))
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'user@example.test' } })
    if (kind === 'register') fireEvent.change(screen.getByLabelText('Display name'), { target: { value: ' User ' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: '\u20ac'.repeat(24) } })
    await act(async () => fireEvent.submit(screen.getByRole('form', { name: kind === 'login' ? 'Sign in' : 'Register account' })))
    expect(authenticate).toHaveBeenCalledWith('user@example.test', '\u20ac'.repeat(24), ...(kind === 'register' ? ['User'] : []))
    expect(await screen.findByText('role-aware landing')).toBeInTheDocument()
  })

  it.each(['login', 'register'] as const)('shows only supported %s controls and returns to the existing public route', async (kind) => {
    const { container } = renderForm(kind)
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /forgot|reset password/i })).not.toBeInTheDocument()
    expect(container.querySelectorAll('input')).toHaveLength(kind === 'login' ? 2 : 3)
    expect(screen.getByLabelText('Email')).toBeRequired()
    expect(screen.getByLabelText('Password')).toBeRequired()
    if (kind === 'register') {
      expect(screen.getByLabelText('Display name')).toHaveAttribute('maxlength', '255')
      expect(screen.getByLabelText('Password')).toHaveAttribute('minlength', '12')
      expect(screen.getByLabelText('Password')).toHaveAttribute('aria-describedby', 'password-help')
      expect(screen.getByText(/Your organization and workspace are created during Admin onboarding, not account creation/)).toBeInTheDocument()
    }
    await userEvent.click(screen.getByRole('link', { name: 'Back to ActFlow' }))
    expect(await screen.findByText('public landing')).toBeInTheDocument()
  })

  it.each(['login', 'register'] as const)('retains native email validity before %s submission', async (kind) => {
    const authenticate = vi.fn()
    renderForm(kind, memoryAuthState({ user: null, [kind]: authenticate }))
    await userEvent.type(screen.getByLabelText('Email'), 'not-an-email')
    if (kind === 'register') await userEvent.type(screen.getByLabelText('Display name'), 'User')
    await userEvent.type(screen.getByLabelText('Password'), 'twelve-chars-long')
    await userEvent.click(screen.getByRole('button', { name: kind === 'login' ? 'Sign In' : 'Create Account' }))
    expect(screen.getByLabelText('Email')).toBeInvalid()
    expect(authenticate).not.toHaveBeenCalled()
  })
})
