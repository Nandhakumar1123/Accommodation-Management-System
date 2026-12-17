import React from 'react'
import { render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import UserManagementPage from './UserManagementPage.jsx'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn() }))
vi.mock('../services/apiClient.js', () => ({ default: api }))

describe('Admin user management', () => {
  beforeEach(() => {
    api.get.mockImplementation(path => {
      if (path === '/users') return Promise.resolve({ data: { items: [{ id: 4, full_name: 'Example Resident', email: 'resident@example.test', mobile_number: '+12025550142', role: 'Resident', is_active: true }], total: 1, pages: 1 } })
      if (path === '/properties/buildings') return Promise.resolve({ data: [] })
      if (path === '/billing/manager-assignments') return Promise.resolve({ data: [] })
      return Promise.resolve({ data: [] })
    })
  })

  it('lists safe account fields and does not offer the Admin role for creation', async () => {
    render(<UserManagementPage />)
    expect(await screen.findByText('Example Resident')).toBeInTheDocument()
    expect(screen.getByText('resident@example.test')).toBeInTheDocument()
    expect(screen.queryByText('hashed_password')).not.toBeInTheDocument()
    const role = screen.getByLabelText('Role')
    expect([...role.options].map(option => option.value)).toEqual(['Resident', 'Accommodation Manager'])
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/residents/eligible-users'))
  })
})
