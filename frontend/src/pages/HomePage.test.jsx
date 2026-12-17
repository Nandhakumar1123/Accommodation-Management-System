import React from 'react'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import HomePage from './HomePage.jsx'

vi.mock('../hooks/useAuth.js', () => ({
  useAuth: () => ({ user: null }),
}))

describe('HomePage', () => {
  it('shows the workspace home without a service check', () => {
    render(
      <MemoryRouter>
        <HomePage />
      </MemoryRouter>,
    )

    expect(screen.getByRole('heading', { name: 'Housing operations, with a new AI search' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Log in' })).toBeInTheDocument()
    expect(screen.queryByText('Retry connection')).not.toBeInTheDocument()
    expect(screen.queryByText('API online')).not.toBeInTheDocument()
    expect(screen.queryByText(/nectar/i)).not.toBeInTheDocument()
  })
})
