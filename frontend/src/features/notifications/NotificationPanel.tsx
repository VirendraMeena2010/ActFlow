import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { notificationClient } from '../../services/notificationClient'
import { NOTIFICATION_TYPE_LABELS, type NotificationItem } from '../../types/notifications'

type LoadState = 'loading' | 'ready' | 'error'

interface PanelData {
  key: string
  state: LoadState
  items: NotificationItem[]
}

const EMPTY: PanelData = { key: '', state: 'loading', items: [] }

function typeLabel(type: string): string {
  return (NOTIFICATION_TYPE_LABELS as Record<string, string>)[type] ?? 'Notice'
}

/**
 * Compact notification indicator for the app header.
 *
 * Notifications are derived server-side from existing records and are entirely
 * additive: a failure here never blocks the page the user is working in.
 * Mark-as-seen is deferred because no read model exists yet.
 *
 * The loaded data is keyed by request identity, so a superseded response can
 * never replace a newer one and no state is set synchronously during an effect.
 */
export function NotificationPanel({ organizationId }: { organizationId: string | null }) {
  const [open, setOpen] = useState(false)
  const [data, setData] = useState<PanelData>(EMPTY)
  const [revision, setRevision] = useState(0)

  const requestKey = organizationId ? `${organizationId}:${revision}` : ''
  const current = data.key === requestKey ? data : { ...EMPTY, state: 'loading' as LoadState }

  useEffect(() => {
    if (!organizationId) return
    const controller = new AbortController()
    const key = `${organizationId}:${revision}`
    notificationClient
      .list(organizationId, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return
        const safe = (Array.isArray(response.items) ? response.items : []).filter(
          (item) => item && typeof item.id === 'string' && item.id.length > 0
        )
        setData({ key, state: 'ready', items: safe })
      })
      .catch(() => {
        if (controller.signal.aborted) return
        setData({ key, state: 'error', items: [] })
      })
    return () => controller.abort()
  }, [organizationId, revision])

  const retry = useCallback(() => setRevision((value) => value + 1), [])
  const state: LoadState = organizationId ? current.state : 'ready'
  const items = organizationId ? current.items : []
  const count = items.length

  return (
    <div className="notification-panel">
      <button
        type="button"
        className="notification-toggle"
        aria-expanded={open}
        aria-controls="notification-list"
        onClick={() => setOpen((value) => !value)}
      >
        Notifications{state === 'ready' && count > 0 ? ` (${count})` : ''}
      </button>
      {open ? (
        <div
          className="notification-list"
          id="notification-list"
          role="region"
          aria-label="Notifications"
        >
          {state === 'loading' ? (
            <p className="notification-state" role="status">
              Loading notifications…
            </p>
          ) : null}
          {state === 'error' ? (
            <div className="notification-state" role="alert">
              <p>Notifications are unavailable right now.</p>
              <button type="button" className="notification-retry" onClick={retry}>
                Retry
              </button>
            </div>
          ) : null}
          {state === 'ready' && count === 0 ? (
            <p className="notification-state">You have no notifications.</p>
          ) : null}
          {state === 'ready' && count > 0 ? (
            <ul className="notification-items">
              {items.map((item) => (
                <li key={item.id} className={`notification-item notification-${item.type}`}>
                  <span className="notification-type">{typeLabel(item.type)}</span>
                  <Link to={item.target} onClick={() => setOpen(false)}>
                    {item.title}
                  </Link>
                  <p className="notification-detail">{item.detail}</p>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
