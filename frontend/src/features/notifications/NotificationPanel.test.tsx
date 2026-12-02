import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'

import { notificationClient } from '../../services/notificationClient'
import type { NotificationItem } from '../../types/notifications'
import { NotificationPanel } from './NotificationPanel'

vi.mock('../../services/notificationClient', () => ({
  notificationClient: { list: vi.fn() },
}))

function item(overrides: Partial<NotificationItem> = {}): NotificationItem {
  return {
    id: 'approval:1',
    type: 'pending_approval',
    title: 'An action proposal is awaiting your approval',
    detail: 'Review the exact parameters before approving.',
    created_at: '2026-11-07T10:00:00Z',
    target: '/approvals',
    ...overrides,
  }
}

function renderPanel(organizationId: string | null = 'o1') {
  return render(
    <MemoryRouter>
      <NotificationPanel organizationId={organizationId} />
    </MemoryRouter>
  )
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(notificationClient.list).mockResolvedValue({
    items: [item()],
    count: 1,
    mark_as_seen_supported: false,
  })
})

describe('NotificationPanel', () => {
  it('loads notifications for the organization and shows a count', async () => {
    renderPanel()

    expect(await screen.findByRole('button', { name: /Notifications \(1\)/ })).toBeInTheDocument()
    expect(notificationClient.list).toHaveBeenCalledWith('o1', expect.anything())
  })

  it('shows a loading state before the list resolves', async () => {
    let resolve: ((value: Awaited<ReturnType<typeof notificationClient.list>>) => void) | null =
      null
    vi.mocked(notificationClient.list).mockReturnValue(
      new Promise((done) => {
        resolve = done
      })
    )
    renderPanel()

    await userEvent.click(screen.getByRole('button', { name: /Notifications/ }))
    expect(screen.getByRole('status')).toHaveTextContent('Loading notifications')

    resolve?.({ items: [item()], count: 1, mark_as_seen_supported: false })
    await waitFor(() => expect(screen.queryByRole('status')).not.toBeInTheDocument())
  })

  it('renders the empty state', async () => {
    vi.mocked(notificationClient.list).mockResolvedValue({
      items: [],
      count: 0,
      mark_as_seen_supported: false,
    })
    renderPanel()

    await userEvent.click(await screen.findByRole('button', { name: /Notifications/ }))
    expect(await screen.findByText('You have no notifications.')).toBeInTheDocument()
  })

  it('renders an explicit error state with retry', async () => {
    vi.mocked(notificationClient.list).mockRejectedValueOnce(new Error('network'))
    renderPanel()

    await userEvent.click(await screen.findByRole('button', { name: /Notifications/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Notifications are unavailable right now.'
    )

    vi.mocked(notificationClient.list).mockResolvedValue({
      items: [item()],
      count: 1,
      mark_as_seen_supported: false,
    })
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('An action proposal is awaiting your approval')).toBeVisible()
  })

  it('links each notification to its destination', async () => {
    renderPanel()

    await userEvent.click(await screen.findByRole('button', { name: /Notifications/ }))
    const link = await screen.findByRole('link', {
      name: 'An action proposal is awaiting your approval',
    })
    expect(link).toHaveAttribute('href', '/approvals')
  })

  it('renders every notification type with a readable label', async () => {
    vi.mocked(notificationClient.list).mockResolvedValue({
      items: [
        item(),
        item({ id: 'failed:1', type: 'failed_execution', title: 'Action failed' }),
        item({ id: 'uncertain:1', type: 'uncertain_execution', title: 'Action unconfirmed' }),
        item({
          id: 'integration:1',
          type: 'integration_sync_error',
          title: 'Sync failing',
          target: '/integrations',
        }),
      ],
      count: 4,
      mark_as_seen_supported: false,
    })
    renderPanel()

    await userEvent.click(await screen.findByRole('button', { name: /Notifications/ }))
    expect(await screen.findByText('Approval')).toBeInTheDocument()
    expect(screen.getByText('Failed')).toBeInTheDocument()
    expect(screen.getByText('Unconfirmed')).toBeInTheDocument()
    expect(screen.getByText('Integration')).toBeInTheDocument()
  })

  it('handles an unknown notification type without crashing', async () => {
    vi.mocked(notificationClient.list).mockResolvedValue({
      items: [item({ id: 'unknown:1', type: 'brand_new' as NotificationItem['type'] })],
      count: 1,
      mark_as_seen_supported: false,
    })
    renderPanel()

    await userEvent.click(await screen.findByRole('button', { name: /Notifications/ }))
    expect(await screen.findByText('Notice')).toBeInTheDocument()
  })

  it('makes no request without an organization', async () => {
    renderPanel(null)

    await waitFor(() => expect(screen.getByRole('button')).toBeInTheDocument())
    expect(notificationClient.list).not.toHaveBeenCalled()
  })
})
