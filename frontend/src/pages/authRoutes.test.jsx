import React from 'react'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { USER_ROLES } from '../auth/roles.js'
import ProtectedRoute from '../components/ProtectedRoute.jsx'
import LoginPage from './LoginPage.jsx'

const authState = vi.hoisted(() => ({
  value: {
    user: null,
    isLoading: false,
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
  },
}))

vi.mock('../hooks/useAuth.js', () => ({
  useAuth: () => authState.value,
}))

function renderLogin() {
  return render(
    <MemoryRouter initialEntries={['/login']}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/resident" element={<p>Resident dashboard destination</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('authentication routes', () => {
  beforeEach(() => {
    authState.value = {
      user: null,
      isLoading: false,
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
    }
  })

  it('redirects a Resident to the Resident dashboard after login', async () => {
    authState.value.login.mockResolvedValue({ role: USER_ROLES.RESIDENT })
    renderLogin()

    fireEvent.change(screen.getByLabelText('Email'), {
      target: { name: 'email', value: 'resident@example.com' },
    })
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { name: 'password', value: 'Valid-password-123' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Log in' }))

    expect(await screen.findByText('Resident dashboard destination')).toBeInTheDocument()
  })

  it('displays login API errors', async () => {
    authState.value.login.mockRejectedValue({
      response: { data: { detail: 'Invalid email or password' } },
    })
    renderLogin()

    fireEvent.change(screen.getByLabelText('Email'), {
      target: { name: 'email', value: 'resident@example.com' },
    })
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { name: 'password', value: 'wrong-password' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Log in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid email or password')
  })

  it('shows an unauthorized page to an Accommodation Manager on Admin routes', async () => {
    authState.value.user = { role: USER_ROLES.MANAGER }
    render(
      <MemoryRouter initialEntries={['/admin']}>
        <Routes>
          <Route element={<ProtectedRoute allowedRoles={[USER_ROLES.ADMIN]} />}>
            <Route path="/admin" element={<p>Admin-only page</p>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    )

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Unauthorized access' })).toBeInTheDocument())
    expect(screen.queryByText('Admin-only page')).not.toBeInTheDocument()
  })
})
