import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import RoomMaintenanceOverviewPage from './RoomMaintenanceOverviewPage.jsx'

vi.mock('../services/apiClient.js', () => ({ default: { get: vi.fn() } }))

const room = {
  room_id: 8,
  building_id: 2,
  building_name: 'North House',
  floor_number: 3,
  room_number: 'G08',
  room_status: 'Available',
  unresolved_request_count: 1,
  highest_unresolved_priority: 'Urgent',
  maintenance_status: 'Open',
  requests: [{ id: 24, title: 'Leaking tap', description: 'Water is leaking under the sink.', priority: 'Urgent', status: 'Open', created_at: '2026-12-12T10:00:00Z', assigned_to: 4, assigned_staff_name: 'Nina Manager' }],
}

function renderPage() {
  return render(<MemoryRouter><RoomMaintenanceOverviewPage /></MemoryRouter>)
}

describe('room maintenance overview', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    apiClient.get.mockImplementation(url => Promise.resolve({
      data: url === '/properties/buildings'
        ? [{ id: 2, name: 'North House' }]
        : { items: [room], total: 1, page: 1, page_size: 12, pages: 1 },
    }))
  })

  it('shows rooms and expands matching maintenance request details', async () => {
    renderPage()
    expect(await screen.findByRole('cell', { name: 'North House' })).toBeInTheDocument()
    expect(screen.getByText('G08')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'View requests' }))
    expect(await screen.findByText('Water is leaking under the sink.')).toBeInTheDocument()
    expect(screen.getByText(/Assigned to Nina Manager/)).toBeInTheDocument()
  })

  it('applies database filters and handles an empty result', async () => {
    apiClient.get.mockImplementation(url => Promise.resolve({
      data: url === '/properties/buildings' ? [{ id: 2, name: 'North House' }] : { items: [], total: 0, page: 1, page_size: 12, pages: 0 },
    }))
    renderPage()
    await screen.findByText('No rooms with unresolved requests')
    fireEvent.change(screen.getByLabelText('Filter building'), { target: { value: '2' } })
    fireEvent.change(screen.getByLabelText('Filter maintenance status'), { target: { value: 'Open' } })
    fireEvent.change(screen.getByLabelText('Filter priority'), { target: { value: 'Urgent' } })
    fireEvent.change(screen.getByLabelText('Search room number'), { target: { value: 'G08' } })
    fireEvent.submit(screen.getByRole('button', { name: 'Apply filters' }).closest('form'))
    await waitFor(() => expect(apiClient.get).toHaveBeenLastCalledWith('/maintenance/rooms-overview', {
      params: { building_id: '2', maintenance_status: 'Open', priority: 'Urgent', search: 'G08', page: 1, page_size: 12 },
    }))
  })

  it('moves through paginated room results', async () => {
    apiClient.get.mockImplementation((url, config) => Promise.resolve({
      data: url === '/properties/buildings'
        ? [{ id: 2, name: 'North House' }]
        : { items: [room], total: 13, page: config.params.page, page_size: 12, pages: 2 },
    }))
    renderPage()
    expect(await screen.findByText('13 rooms · Page 1 of 2')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(apiClient.get).toHaveBeenLastCalledWith('/maintenance/rooms-overview', {
      params: { page: 2, page_size: 12 },
    }))
    expect(await screen.findByText('13 rooms · Page 2 of 2')).toBeInTheDocument()
  })

  it('shows API errors', async () => {
    apiClient.get.mockImplementation(url => url === '/properties/buildings'
      ? Promise.resolve({ data: [] })
      : Promise.reject({ response: { data: { detail: 'Access denied' } } }))
    renderPage()
    expect(await screen.findByRole('alert')).toHaveTextContent('Access denied')
    cleanup()
  })
})
