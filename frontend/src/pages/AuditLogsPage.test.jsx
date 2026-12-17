import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import AuditLogsPage from './AuditLogsPage.jsx'

vi.mock('../services/apiClient.js', () => ({ default: { get: vi.fn() } }))

afterEach(() => { cleanup(); vi.clearAllMocks() })

describe('AuditLogsPage', () => {
  it('loads activity and applies filters and pagination', async () => {
    apiClient.get.mockResolvedValue({ data: { items: [{ id: 1, actor_name: 'Alex Admin', action_type: 'updated', entity_type: 'property', entity_id: 2, description: 'Building updated', changes: null, created_at: '2026-12-14T10:00:00Z' }], total: 26, pages: 2 } })
    render(<AuditLogsPage />)
    expect(await screen.findByText('Building updated')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Action'), { target: { value: 'created' } })
    await waitFor(() => expect(apiClient.get).toHaveBeenLastCalledWith('/audit-logs', expect.objectContaining({ params: expect.objectContaining({ action: 'created' }) })))
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(apiClient.get).toHaveBeenLastCalledWith('/audit-logs', expect.objectContaining({ params: expect.objectContaining({ page: 2 }) })))
  })

  it('shows loading, empty and error states', async () => {
    let resolve
    apiClient.get.mockReturnValueOnce(new Promise(r => { resolve = r }))
    render(<AuditLogsPage />)
    expect(screen.getByRole('status')).toHaveTextContent('Loading')
    resolve({ data: { items: [], total: 0, pages: 0 } })
    expect(await screen.findByText('No activity found.')).toBeInTheDocument()
    apiClient.get.mockRejectedValueOnce({ response: { data: { detail: 'Unavailable' } } })
    fireEvent.change(screen.getByLabelText('Action'), { target: { value: 'bad' } })
    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable')
  })
})
