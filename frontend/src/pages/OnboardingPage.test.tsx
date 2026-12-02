import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { AuthContext } from '../state/authContext'
import { OrgContext } from '../state/orgContext'
import { memoryAuthState, memoryOrgState, memoryOrganization } from '../test/memoryFixtures'
import { OnboardingPage } from './OnboardingPage'

function renderPage(org = memoryOrgState({ currentOrg: null, currentOrgId: null, access: null, currentWorkspace: null }), auth = memoryAuthState(), path = '/onboarding') {
  function tree(state = org, identity = auth) { return <MemoryRouter initialEntries={[path]}><AuthContext.Provider value={identity}><OrgContext.Provider value={state}><Routes><Route path="/onboarding" element={<OnboardingPage />} /><Route path="/start" element={<div>authorized landing</div>} /></Routes></OrgContext.Provider></AuthContext.Provider></MemoryRouter> }
  const view = render(tree())
  return { ...view, changeIdentity: (identity: ReturnType<typeof memoryAuthState>) => view.rerender(tree(org, identity)) }
}

describe('Organization onboarding', () => {
  it('offers organization creation to a fresh identity', () => {
    renderPage()
    expect(screen.getByRole('button', { name: 'Create organization' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Accept invitation' })).not.toBeInTheDocument()
  })

  it('creates only an organization for a fresh identity and leaves workspace creation/assignment separate', async () => {
    const createOrganization = vi.fn().mockResolvedValue(memoryOrganization)
    const createWorkspace = vi.fn()
    renderPage(memoryOrgState({ currentOrg: null, currentOrgId: null, access: null, currentWorkspace: null, createOrganization, createWorkspace }))
    await userEvent.type(screen.getByLabelText('Organization name'), 'New organization')
    await userEvent.type(screen.getByLabelText('Organization slug'), 'new-organization')
    await userEvent.click(screen.getByRole('button', { name: 'Create organization' }))
    expect(createOrganization).toHaveBeenCalledWith({ name: 'New organization', slug: 'new-organization' })
    expect(createWorkspace).not.toHaveBeenCalled()
  })

  it('does not show invitation acceptance in the employee journey', () => {
    const { container } = renderPage(memoryOrgState({ access: { organization_id: 'o1', role: 'member', environment: 'employee', workspace_id: null, can_create_workspaces: false } }))
    expect(screen.queryByRole('button', { name: 'Accept invitation' })).not.toBeInTheDocument()
    expect(container.querySelector('button')).toBeNull()
  })

  it('continues to Admin Portal after organization creation', async () => {
    const createOrganization = vi.fn().mockResolvedValue(memoryOrganization)
    renderPage(memoryOrgState({ currentOrg: null, currentOrgId: null, access: null, currentWorkspace: null, createOrganization }))
    await userEvent.type(screen.getByLabelText('Organization name'), 'New organization')
    await userEvent.type(screen.getByLabelText('Organization slug'), 'new-organization')
    await userEvent.click(screen.getByRole('button', { name: 'Create organization' }))
    expect(await screen.findByText('authorized landing')).toBeInTheDocument()
  })
})
