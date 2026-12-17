import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import { USER_ROLES } from '../auth/roles.js'
import { ResidentsPage, ResidentFormPage } from './ResidentsPage.jsx'

const auth = vi.hoisted(() => ({ user: { role: 'Admin' } }))
vi.mock('../hooks/useAuth.js', () => ({ useAuth: () => auth }))
vi.mock('../services/apiClient.js', () => ({ default: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn() } }))

const profile = { id: 7, user_id: 21, user: { id: 21, full_name: 'Asha Resident' }, employee_id: 'EMP-21', phone_number: '+919876543210', department: 'Engineering', designation: 'Engineer', date_of_joining: '2022-01-10', gender: 'Female', emergency_contact_name: 'Ravi', emergency_contact_number: '9876543210', address: 'Campus Road', status: 'Active' }

function renderRoutes(start) {
  return render(<MemoryRouter initialEntries={[start]}><Routes>
    <Route path="/residents" element={<ResidentsPage/>}/>
    <Route path="/residents/new" element={<ResidentFormPage/>}/>
    <Route path="/residents/:residentId" element={<p>Resident details destination</p>}/>
  </Routes></MemoryRouter>)
}

describe('resident management pages', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    auth.user = { role: USER_ROLES.ADMIN }
    apiClient.get.mockResolvedValue({ data: [{ id: 21, full_name: 'Asha Resident' }] })
  })

  it('lists residents and exposes create controls to Admins', async () => {
    apiClient.get.mockImplementation(url => Promise.resolve({ data: url === '/residents'
      ? { items: [profile], total: 1, page: 1, page_size: 10, pages: 1 }
      : [{ id: 21, full_name: 'Asha Resident' }] }))
    renderRoutes('/residents')
    expect(await screen.findByText('Asha Resident')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '+ Add Resident' }))
    expect(await screen.findByRole('heading', { name: 'Add resident' })).toBeInTheDocument()
    expect(screen.getByLabelText('Existing Resident account')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('link', { name: 'Cancel' }))
    expect(await screen.findByRole('heading', { name: 'Resident management' })).toBeInTheDocument()
  })

  it('applies resident filters and clear filters reloads the full accessible list', async () => {
    const secondProfile = { ...profile, id: 8, employee_id: 'EMP-22', user: { id: 22, full_name: 'Bela Resident' } }
    apiClient.get.mockImplementation((url, { params }) => Promise.resolve({
      data: params.q || params.department || params.status
        ? { items: [profile], total: 1, page: 1, page_size: 10, pages: 1 }
        : { items: [profile, secondProfile], total: 2, page: 1, page_size: 10, pages: 1 },
    }))
    renderRoutes('/residents')
    await screen.findByText('Asha Resident')

    fireEvent.change(screen.getByLabelText('Search residents'), { target: { value: '102' } })
    fireEvent.change(screen.getByLabelText('Filter department'), { target: { value: 'IT' } })
    fireEvent.change(screen.getByLabelText('Filter status'), { target: { value: 'Active' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))

    await waitFor(() => expect(apiClient.get).toHaveBeenLastCalledWith('/residents', {
      params: expect.objectContaining({ q: '102', department: 'IT', status: 'Active' }),
    }))
    expect(await screen.findByText('EMP-21')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    await waitFor(() => expect(apiClient.get).toHaveBeenLastCalledWith('/residents', {
      params: expect.objectContaining({ q: '', department: '', status: '' }),
    }))
    expect(await screen.findByText('Bela Resident')).toBeInTheDocument()
  })

  it('shows API errors separately from an empty resident list', async () => {
    apiClient.get.mockRejectedValue({ response: { data: { detail: 'Resident service unavailable' } } })
    renderRoutes('/residents')

    expect(await screen.findByRole('alert')).toHaveTextContent('Resident service unavailable')
    expect(screen.getByText('Resident profiles could not be loaded.')).toBeInTheDocument()
    expect(screen.queryByText('No resident profiles found.')).not.toBeInTheDocument()
  })

  it('creates a profile, returns to the list and shows success', async () => {
    apiClient.post.mockResolvedValue({ data: profile })
    apiClient.get.mockImplementation(url => Promise.resolve({ data: url === '/billing/buildings'
      ? [{ id: 3, name: 'North House' }]
      : url === '/residents/eligible-users' ? [{ id: 21, full_name: 'Asha Resident' }]
        : { items: [profile], total: 1, page: 1, page_size: 10, pages: 1 } }))
    renderRoutes('/residents/new')
    fireEvent.change(await screen.findByLabelText('Resident building'), { target: { value: '3' } })
    fireEvent.change(await screen.findByLabelText('Existing Resident account'), { target: { value: '21' } })
    const values = {
      'Employee ID': 'EMP-21', 'Phone number': '+919876543210', Department: 'Engineering',
      Designation: 'Engineer', 'Date of joining': '2022-01-10', Gender: 'Female',
      'Emergency contact name': 'Ravi', 'Emergency contact number': '9876543210', Address: 'Campus Road',
    }
    Object.entries(values).forEach(([label, value]) => fireEvent.change(screen.getByLabelText(label), { target: { value } }))
    fireEvent.submit(screen.getByRole('button', { name: 'Create resident' }).closest('form'))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/residents', expect.objectContaining({ user_id: 21, building_id: '3', employee_id: 'EMP-21' })))
    expect(await screen.findByText('Resident profile created successfully.')).toHaveAttribute('role', 'status')
    expect(await screen.findByText('Asha Resident')).toBeInTheDocument()
    expect(apiClient.get).toHaveBeenCalledWith('/residents', expect.objectContaining({ params: expect.objectContaining({ page: 1 }) }))
  })

  it('displays API field validation errors when profile creation fails', async () => {
    apiClient.post.mockRejectedValue({
      response: { data: { detail: [{ loc: ['body', 'employee_id'], msg: 'Employee ID already exists' }] } },
    })
    renderRoutes('/residents/new')
    apiClient.get.mockImplementation(url => Promise.resolve({ data: url === '/billing/buildings' ? [{ id: 3, name: 'North House' }] : [{ id: 21, full_name: 'Asha Resident' }] }))
    fireEvent.change(await screen.findByLabelText('Resident building'), { target: { value: '3' } })
    fireEvent.change(await screen.findByLabelText('Existing Resident account'), { target: { value: '21' } })
    const values = {
      'Employee ID': 'EMP-21', 'Phone number': '+919876543210', Department: 'Engineering',
      Designation: 'Engineer', 'Date of joining': '2022-01-10', Gender: 'Female',
      'Emergency contact name': 'Ravi', 'Emergency contact number': '9876543210', Address: 'Campus Road',
    }
    Object.entries(values).forEach(([label, value]) => fireEvent.change(screen.getByLabelText(label), { target: { value } }))
    fireEvent.submit(screen.getByRole('button', { name: 'Create resident' }).closest('form'))
    expect(await screen.findByRole('alert')).toHaveTextContent('employee_id: Employee ID already exists')
  })

  it('scopes Manager eligible accounts to the selected assigned building', async () => {
    auth.user = { role: USER_ROLES.MANAGER }
    apiClient.get.mockImplementation((url, config) => Promise.resolve({ data: url === '/billing/buildings'
      ? [{ id: 8, name: 'Assigned House' }]
      : url === '/residents/eligible-users' && config?.params?.building_id === 8
        ? [{ id: 31, full_name: 'Nila Resident' }]
        : [] }))
    renderRoutes('/residents/new')

    const building = await screen.findByLabelText('Resident building')
    expect(building.querySelectorAll('option')).toHaveLength(2)
    expect(apiClient.get).not.toHaveBeenCalledWith('/residents/eligible-users', expect.anything())
    fireEvent.change(building, { target: { value: '8' } })
    expect(await screen.findByRole('option', { name: 'Nila Resident · #31' })).toBeInTheDocument()
    expect(apiClient.get).toHaveBeenCalledWith('/residents/eligible-users', { params: { building_id: 8 } })
    expect(screen.queryByRole('button', { name: 'Assign for Manager onboarding' })).not.toBeInTheDocument()
  })

  it('lets Admin assign an eligible account for Manager onboarding', async () => {
    apiClient.post.mockResolvedValue({ data: { id: 4 } })
    apiClient.get.mockImplementation(url => Promise.resolve({ data: url === '/billing/buildings'
      ? [{ id: 3, name: 'North House' }]
      : url === '/residents/eligible-users' ? [{ id: 21, full_name: 'Asha Resident' }] : [] }))
    renderRoutes('/residents/new')
    fireEvent.change(await screen.findByLabelText('Resident building'), { target: { value: '3' } })
    fireEvent.change(await screen.findByLabelText('Existing Resident account'), { target: { value: '21' } })
    fireEvent.click(screen.getByRole('button', { name: 'Assign for Manager onboarding' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Account assigned to this building for Manager onboarding.')
    expect(apiClient.post).toHaveBeenCalledWith('/residents/onboarding-assignments', { user_id: 21, building_id: 3 })
  })

  it('does not show resident creation controls to Resident accounts', async () => {
    auth.user = { role: USER_ROLES.RESIDENT }
    apiClient.get.mockResolvedValue({ data: { items: [profile], total: 1, page: 1, page_size: 10, pages: 1 } })
    renderRoutes('/residents')
    expect(await screen.findByText('Asha Resident')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '+ Add Resident' })).not.toBeInTheDocument()
  })
})
