import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import NotificationBell from './NotificationBell.jsx'

vi.mock('../services/apiClient.js', () => ({ default: { get: vi.fn(), patch: vi.fn() } }))

const item = {
  id: 8,
  notification_type: 'maintenance',
  title: 'Request updated',
  message: 'Your repair request was resolved.',
  related_entity_type: 'maintenance_request',
  related_entity_id: 4,
  created_at: '2026-12-14T08:00:00Z',
  is_read: false,
  read_at: null,
}

describe('NotificationBell', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    apiClient.get.mockImplementation(path => Promise.resolve({
      data: path === '/notifications/unread-count'
        ? { unread_count: 1 }
        : { items: [item], total: 1, page: 1, page_size: 10, pages: 1 },
    }))
    apiClient.patch.mockImplementation(path => Promise.resolve({
      data: path.endsWith('/read') ? { ...item, is_read: true, read_at: '2026-12-14T09:00:00Z' } : { updated_count: 1 },
    }))
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('shows unread count and loads notification title, message, date and type', async () => {
    render(<NotificationBell/>)
    const bell = await screen.findByRole('button', { name: 'Notifications, 1 unread' })
    fireEvent.click(bell)

    expect(await screen.findByText('Request updated')).toBeInTheDocument()
    expect(screen.getByText('Your repair request was resolved.')).toBeInTheDocument()
    expect(screen.getByText('maintenance')).toBeInTheDocument()
    expect(screen.getByRole('time')).toHaveAttribute('dateTime', item.created_at)
  })

  it('marks an individual notification read and updates the badge', async () => {
    render(<NotificationBell/>)
    fireEvent.click(await screen.findByRole('button', { name: 'Notifications, 1 unread' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Mark Request updated as read' }))

    await waitFor(() => expect(apiClient.patch).toHaveBeenCalledWith('/notifications/8/read'))
    expect(await screen.findByRole('button', { name: 'Notifications, 0 unread' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Mark Request updated as read' })).not.toBeInTheDocument()
  })

  it('marks all notifications read and handles the empty state', async () => {
    render(<NotificationBell/>)
    fireEvent.click(await screen.findByRole('button', { name: 'Notifications, 1 unread' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Mark all read' }))
    await waitFor(() => expect(apiClient.patch).toHaveBeenCalledWith('/notifications/read-all'))
    expect(await screen.findByRole('button', { name: 'Notifications, 0 unread' })).toBeInTheDocument()

    apiClient.get.mockResolvedValue({ data: { unread_count: 0, items: [], total: 0, page: 1, page_size: 10, pages: 0 } })
    fireEvent.click(screen.getByRole('button', { name: 'Notifications, 0 unread' }))
    fireEvent.click(screen.getByRole('button', { name: 'Notifications, 0 unread' }))
    expect(await screen.findByText('You have no notifications.')).toBeInTheDocument()
  })

  it('shows loading and API error states', async () => {
    let resolveList
    apiClient.get.mockImplementation(path => path === '/notifications/unread-count'
      ? Promise.resolve({ data: { unread_count: 0 } })
      : new Promise(resolve => { resolveList = resolve }))
    render(<NotificationBell/>)
    fireEvent.click(await screen.findByRole('button', { name: 'Notifications, 0 unread' }))
    expect(screen.getByRole('status')).toHaveTextContent('Loading notifications')
    resolveList({ data: { items: [], total: 0, page: 1, page_size: 10, pages: 0 } })
    expect(await screen.findByText('You have no notifications.')).toBeInTheDocument()

    apiClient.get.mockImplementation(path => path === '/notifications/unread-count'
      ? Promise.resolve({ data: { unread_count: 0 } })
      : Promise.reject({ response: { data: { detail: 'Notifications unavailable' } } }))
    fireEvent.click(screen.getByRole('button', { name: 'Notifications, 0 unread' }))
    fireEvent.click(screen.getByRole('button', { name: 'Notifications, 0 unread' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Notifications unavailable')
  })
})
