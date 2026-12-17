import { useCallback, useEffect, useRef, useState } from 'react'
import apiClient from '../services/apiClient.js'

const errorText = error => {
  const detail = error.response?.data?.detail
  return Array.isArray(detail) ? detail.map(item => item.msg).join(', ') : detail || 'Could not load notifications.'
}

function notificationDate(value) {
  return new Date(value).toLocaleString()
}

export default function NotificationBell() {
  const [unreadCount, setUnreadCount] = useState(0)
  const [notifications, setNotifications] = useState([])
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [actionId, setActionId] = useState(null)
  const [markingAll, setMarkingAll] = useState(false)
  const [error, setError] = useState('')
  const openRef = useRef(false)

  const refreshCount = useCallback(async () => {
    try {
      const { data } = await apiClient.get('/notifications/unread-count')
      setUnreadCount(data.unread_count)
    } catch (reason) {
      setError(errorText(reason))
    }
  }, [])

  const loadNotifications = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [listResponse, countResponse] = await Promise.all([
        apiClient.get('/notifications', { params: { page: 1, page_size: 10 } }),
        apiClient.get('/notifications/unread-count'),
      ])
      setNotifications(listResponse.data.items)
      setUnreadCount(countResponse.data.unread_count)
    } catch (reason) {
      setError(errorText(reason))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refreshCount()
    function handleFocus() {
      if (openRef.current) loadNotifications()
      else refreshCount()
    }
    window.addEventListener('focus', handleFocus)
    return () => window.removeEventListener('focus', handleFocus)
  }, [loadNotifications, refreshCount])

  function toggleDropdown() {
    const shouldOpen = !open
    openRef.current = shouldOpen
    setOpen(shouldOpen)
    if (shouldOpen) loadNotifications()
  }

  async function markRead(notificationId) {
    setActionId(notificationId)
    setError('')
    try {
      const { data } = await apiClient.patch(`/notifications/${notificationId}/read`)
      setNotifications(items => items.map(item => item.id === notificationId ? data : item))
      setUnreadCount(count => Math.max(0, count - 1))
    } catch (reason) {
      setError(errorText(reason))
    } finally {
      setActionId(null)
    }
  }

  async function markAllRead() {
    setMarkingAll(true)
    setError('')
    try {
      await apiClient.patch('/notifications/read-all')
      setNotifications(items => items.map(item => ({
        ...item,
        is_read: true,
        read_at: item.read_at || new Date().toISOString(),
      })))
      setUnreadCount(0)
    } catch (reason) {
      setError(errorText(reason))
    } finally {
      setMarkingAll(false)
    }
  }

  return (
    <div className="relative">
      <button
        aria-label={`Notifications, ${unreadCount} unread`}
        aria-expanded={open}
        className="relative inline-flex size-9 items-center justify-center rounded-full text-[#176f65] hover:bg-[#edf5f1]"
        onClick={toggleDropdown}
        type="button"
      >
        <svg aria-hidden="true" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8" viewBox="0 0 24 24">
          <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" strokeLinecap="round" strokeLinejoin="round"/>
        </svg>
        {unreadCount > 0 && <span className="absolute -right-1 -top-1 min-w-5 rounded-full bg-rose-600 px-1 text-center text-[10px] font-bold leading-5 text-white">{unreadCount > 99 ? '99+' : unreadCount}</span>}
      </button>
      {open && <section aria-label="Notifications" className="absolute right-0 top-full z-50 mt-2 w-[min(24rem,calc(100vw-2rem))] overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl">
        <header className="flex items-center justify-between border-b px-4 py-3">
          <h2 className="font-bold">Notifications</h2>
          <button className="text-xs font-semibold text-emerald-800 disabled:opacity-50" disabled={unreadCount === 0 || markingAll} onClick={markAllRead} type="button">
            {markingAll ? 'Marking…' : 'Mark all read'}
          </button>
        </header>
        {error && <p className="m-3 rounded bg-red-50 p-2 text-xs text-red-800" role="alert">{error}</p>}
        {loading ? <p className="p-5 text-sm text-slate-500" role="status">Loading notifications…</p>
          : notifications.length === 0 ? <p className="p-5 text-sm text-slate-500">You have no notifications.</p>
            : <ul className="max-h-[min(70vh,28rem)] divide-y divide-slate-100 overflow-y-auto">
              {notifications.map(item => <li className={`p-4 ${item.is_read ? 'bg-white' : 'bg-emerald-50/60'}`} key={item.id}>
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-emerald-800">{item.notification_type}</p>
                    <h3 className="mt-1 text-sm font-bold">{item.title}</h3>
                    <p className="mt-1 break-words text-sm text-slate-600">{item.message}</p>
                    <time className="mt-2 block text-xs text-slate-500" dateTime={item.created_at}>{notificationDate(item.created_at)}</time>
                  </div>
                  {!item.is_read && <button aria-label={`Mark ${item.title} as read`} className="shrink-0 text-xs font-semibold text-emerald-800 disabled:opacity-50" disabled={actionId === item.id} onClick={() => markRead(item.id)} type="button">{actionId === item.id ? 'Saving…' : 'Mark read'}</button>}
                </div>
              </li>)}
            </ul>}
      </section>}
    </div>
  )
}
