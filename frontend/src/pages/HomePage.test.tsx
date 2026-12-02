import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from '../App'

describe('public ActFlow landing page', () => {
  beforeEach(() => {
    localStorage.clear()
    window.history.replaceState({}, '', '/')
  })
  afterEach(() => window.history.replaceState({}, '', '/'))

  it('renders the public product story independently of the application shell and without domain requests', () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const { container } = render(<App />)

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Your business moves.ActFlow keeps it in sync.')
    expect(screen.getByRole('navigation', { name: 'Landing navigation' })).toBeInTheDocument()
    expect(container.querySelector('.app-shell')).not.toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Primary navigation' })).not.toBeInTheDocument()
    for (const feature of ['AI Executive Assistant', 'Business Memory', 'Daily Workspace', 'Email Intelligence', 'Calendar Intelligence', 'Controlled AI Execution']) {
      expect(screen.getByRole('heading', { name: feature })).toBeInTheDocument()
    }
    expect(screen.getByText(/Illustrative content, not live workspace data/)).toBeInTheDocument()
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it.each([
    { name: 'Sign In', route: '/login', form: 'Sign in' },
    { name: 'Get Started', route: '/register', form: 'Register account' },
  ])('hands $name to the existing $route route in the dedicated public auth layout', async ({ name, route, form }) => {
    const { container } = render(<App />)
    const navigation = screen.getByRole('navigation', { name: 'Landing navigation' })
    const link = within(navigation).getByRole('link', { name })
    expect(link).toHaveAttribute('href', route)

    await userEvent.click(link)

    expect(window.location.pathname).toBe(route)
    expect(screen.getByRole('form', { name: form })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Primary navigation' })).not.toBeInTheDocument()
    expect(container.querySelector('.af-auth-page')).toBeInTheDocument()
    expect(container.querySelector('.app-shell')).not.toBeInTheDocument()
    expect(container.querySelector('.lp-hero')).not.toBeInTheDocument()
    if (route === '/register') expect(screen.getByText(/Your organization and workspace are created during Admin onboarding, not account creation/)).toBeInTheDocument()
  })

  it('gives every section link a real target and uses only established account routes', () => {
    render(<App />)
    for (const link of screen.getAllByRole('link')) {
      const href = link.getAttribute('href') ?? ''
      if (href.startsWith('#')) expect(document.getElementById(href.slice(1))).not.toBeNull()
      else expect(['/', '/login', '/register']).toContain(href)
    }
    expect(screen.getByRole('link', { name: 'Sign Up' })).toHaveAttribute('href', '/register')
  })

  it('switches between distinct illustrative conversational spaces without sending messages or fetching data', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    render(<App />)
    const daily = screen.getByRole('button', { name: 'Daily Workspace' })
    const assistant = screen.getByRole('button', { name: 'General Assistant' })
    expect(daily).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText('What needs my attention today?')).toBeInTheDocument()

    await userEvent.click(assistant)
    expect(assistant).toHaveAttribute('aria-pressed', 'true')
    expect(daily).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByText('How should we approach our next launch?')).toBeInTheDocument()
    expect(screen.queryByText('What needs my attention today?')).not.toBeInTheDocument()
    expect(screen.getByText('Independent conversation histories')).toBeInTheDocument()

    await userEvent.click(daily)
    expect(screen.getByText('What needs my attention today?')).toBeInTheDocument()
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('supports navigation disclosure, Escape focus recovery, and closing after a section selection', async () => {
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'Open navigation' }))
    const toggle = screen.getByRole('button', { name: 'Close navigation' })
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(toggle).toHaveAttribute('aria-controls', 'landing-navigation')
    await userEvent.keyboard('{Escape}')
    expect(screen.getByRole('button', { name: 'Open navigation' })).toHaveFocus()

    await userEvent.click(screen.getByRole('button', { name: 'Open navigation' }))
    await userEvent.click(within(screen.getByRole('navigation', { name: 'Landing navigation' })).getByRole('link', { name: 'Features' }))
    expect(screen.getByRole('button', { name: 'Open navigation' })).toHaveAttribute('aria-expanded', 'false')
  })

  it('shows a truthful demo placeholder with no video URL, iframe, or nonfunctional play button', () => {
    const { container } = render(<App />)
    expect(screen.getByText('Product demo coming soon')).toBeInTheDocument()
    expect(container.querySelector('iframe')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /demo|watch|play/i })).not.toBeInTheDocument()
  })

  it('makes legal placeholders explicit through working disclosures instead of fabricated policies', async () => {
    render(<App />)
    const privacy = screen.getByText(/The Privacy Policy is not yet published/)
    const terms = screen.getByText(/The Terms of Service are not yet published/)
    expect(privacy).not.toBeVisible()
    expect(terms).not.toBeVisible()
    await userEvent.click(screen.getByText('Privacy Policy', { exact: true }))
    await userEvent.click(screen.getByText('Terms of Service', { exact: true }))
    expect(privacy).toBeVisible()
    expect(terms).toBeVisible()
  })
})
