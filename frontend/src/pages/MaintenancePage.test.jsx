import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import { USER_ROLES } from '../auth/roles.js'
import { MaintenanceCreatePage, MaintenanceDetailsPage, MaintenancePage } from './MaintenancePage.jsx'

const auth = vi.hoisted(() => ({ user: { role: 'Admin' } }))
vi.mock('../hooks/useAuth.js', () => ({ useAuth: () => auth }))
vi.mock('../services/apiClient.js', () => ({ default: { get: vi.fn(), post: vi.fn(), patch: vi.fn() } }))

const request = { id: 4, title: 'Leaking tap', description: 'Water is leaking from the bathroom tap.', category: 'Plumbing', priority: 'High', status: 'Open', reported_by: 7, reporter_name: 'Asha Resident', building_id: 2, building_name: 'North House', floor_name: 'Ground', room_id: 8, room_number: 'G08', bed_id: null, bed_number: null, assigned_to: null, assignee_name: null, resolution_notes: null, reported_at: '2026-12-12T10:00:00Z', assigned_at: null, resolved_at: null, created_at: '2026-12-12T10:00:00Z', updated_at: '2026-12-12T10:00:00Z', history: [] }
function routes(path) { return render(<MemoryRouter initialEntries={[path]}><Routes><Route path="/maintenance" element={<MaintenancePage/>}/><Route path="/maintenance/my-requests" element={<MaintenancePage mine/>}/><Route path="/maintenance/new" element={<MaintenanceCreatePage/>}/><Route path="/maintenance/:requestId" element={<MaintenanceDetailsPage/>}/><Route path="/destination" element={<p>Request destination</p>}/></Routes></MemoryRouter>) }

describe('maintenance pages', () => {
  beforeEach(() => { vi.clearAllMocks(); auth.user = { role: USER_ROLES.ADMIN }; apiClient.get.mockResolvedValue({ data: [] }) })

  it('lists requests and management controls according to role', async () => {
    apiClient.get.mockImplementation(url => Promise.resolve({ data: url === '/properties/buildings' ? [] : { items: [request], total: 1, pages: 1, page: 1 } }))
    routes('/maintenance')
    expect(await screen.findByRole('link', { name: 'Leaking tap' })).toHaveAttribute('href', '/maintenance/4')
    expect(screen.getByRole('button', { name: 'Apply filters' })).toBeInTheDocument()
    cleanup()

    auth.user = { role: USER_ROLES.RESIDENT }
    apiClient.get.mockClear()
    apiClient.get.mockImplementation(url => Promise.resolve({ data: url === '/properties/buildings' ? [] : { items: [request], total: 1, pages: 1, page: 1 } }))
    routes('/maintenance')
    expect(await screen.findByRole('link', { name: 'Leaking tap' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Apply filters' })).not.toBeInTheDocument()
  })

  it('creates a maintenance request from the report form', async () => {
    auth.user = { role: USER_ROLES.RESIDENT }
    apiClient.get.mockImplementation(url => Promise.resolve({ data: url === '/maintenance/my-location' ? { available: true, building: { id: 2, name: 'North House' }, floor: { id: 3, name: 'Ground', number: 0 }, room: { id: 8, number: 'G08' }, bed: { id: 12, number: 'B-1' } } : [] }))
    apiClient.post.mockResolvedValue({ data: request })
    routes('/maintenance/new')
    fireEvent.change(await screen.findByLabelText('Title'), { target: { value: 'Leaking tap' } })
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Water is leaking from the bathroom tap.' } })
    expect(screen.getByText('North House / Ground / Room G08 / Bed B-1')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Issue location'), { target: { value: 'Room' } })
    fireEvent.submit(screen.getByRole('button', { name: 'Submit request' }).closest('form'))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/maintenance', expect.objectContaining({ title: 'Leaking tap', building_id: 2, room_id: 8, bed_id: null })))
    expect(apiClient.get).toHaveBeenCalledWith('/maintenance/my-location')
    expect(apiClient.get).not.toHaveBeenCalledWith('/properties/buildings')
  })

  it('explains when the Resident has no active accommodation assignment', async () => {
    auth.user = { role: USER_ROLES.RESIDENT }
    apiClient.get.mockResolvedValue({ data: { available: false, message: 'Your accommodation assignment is not available. Please ask accommodation staff to complete onboarding.' } })
    routes('/maintenance/new')
    expect(await screen.findByRole('alert')).toHaveTextContent('ask accommodation staff to complete onboarding')
    expect(screen.queryByRole('button', { name: 'Submit request' })).not.toBeInTheDocument()
  })

  it('keeps authorized building selection available to Admins and Managers', async () => {
    for (const role of [USER_ROLES.ADMIN, USER_ROLES.MANAGER]) {
      cleanup()
      auth.user = { role }
      apiClient.get.mockImplementation(url => Promise.resolve({ data: url === '/properties/buildings' ? [{ id: 2, name: 'North House' }] : url === '/residents' ? { items: [ { id: 7, employee_id: 'E-7', user: { full_name: 'Resident' } } ] } : [] }))
      routes('/maintenance/new')
      expect(await screen.findByRole('option', { name: 'North House' })).toBeInTheDocument()
      expect(screen.getByLabelText('Resident')).toBeInTheDocument()
    }
  })

  it('hides assignment and status actions from Residents', async () => {
    auth.user = { role: USER_ROLES.RESIDENT }
    apiClient.get.mockImplementation(url => Promise.resolve({ data: url === '/maintenance/4' ? request : [] }))
    routes('/maintenance/4')
    expect(await screen.findByText('Request history')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Assign request' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Update status' })).not.toBeInTheDocument()
  })
})
