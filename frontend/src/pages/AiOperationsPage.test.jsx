import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import AiOperationsPage from './AiOperationsPage.jsx'

vi.mock('../services/apiClient.js', () => ({
  default: { post: vi.fn() },
}))

vi.mock('../hooks/useAuth.js', () => ({
  useAuth: () => ({ user: { role: 'Accommodation Manager' } }),
}))

const baseResponse = {
  status: 'completed',
  intent: 'unpaid_bills',
  summary: 'Showing unpaid bills',
  parameters: {},
  message: 'Here are the unpaid bills.',
  results: [{ charge_id: 3, resident_name: 'Meena', amount_due: '4200.00' }],
  result_count: 1,
  requires_confirmation: false,
  original_query: 'Show unpaid employee bills',
}

function response(overrides = {}) {
  return { data: { ...baseResponse, ...overrides } }
}

describe('AI operations page', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('runs a read command and displays results', async () => {
    apiClient.post.mockResolvedValue(response())
    render(<AiOperationsPage />)

    fireEvent.change(screen.getByLabelText('What would you like to do?'), {
      target: { value: 'Show unpaid employee bills' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Run command' }))

    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith(
      '/ai-operations/execute',
      { query: 'Show unpaid employee bills', confirmed: false, page: 1, page_size: 20 },
    ))
    expect(await screen.findByText('Here are the unpaid bills.')).toBeInTheDocument()
    expect(screen.getByText('Meena')).toBeInTheDocument()
    expect(screen.getByText('1 result')).toBeInTheDocument()
  })

  it('requires confirmation before executing a change', async () => {
    apiClient.post
      .mockResolvedValueOnce(response({
        status: 'confirmation_required',
        intent: 'generate_bills',
        summary: 'Generate monthly rent bills for North House',
        message: 'This will create charges for the current month.',
        results: [],
        result_count: 0,
        requires_confirmation: true,
        original_query: 'Generate monthly bills for North House',
      }))
      .mockResolvedValueOnce(response({
        status: 'completed',
        intent: 'generate_bills',
        summary: 'Generated monthly bills',
        message: '12 charges were created.',
        results: [],
        result_count: 0,
      }))
    render(<AiOperationsPage />)

    fireEvent.change(screen.getByLabelText('What would you like to do?'), {
      target: { value: 'Generate monthly bills for North House' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Run command' }))

    expect(await screen.findByText('Please confirm this change')).toBeInTheDocument()
    expect(apiClient.post).toHaveBeenCalledTimes(1)
    expect(apiClient.post).toHaveBeenLastCalledWith(
      '/ai-operations/execute',
      { query: 'Generate monthly bills for North House', confirmed: false, page: 1, page_size: 20 },
    )

    fireEvent.click(screen.getByRole('button', { name: 'Confirm and run' }))

    await waitFor(() => expect(apiClient.post).toHaveBeenCalledTimes(2))
    expect(apiClient.post).toHaveBeenLastCalledWith(
      '/ai-operations/execute',
      { query: 'Generate monthly bills for North House', confirmed: true, page: 1, page_size: 20 },
    )
    expect(await screen.findByText('12 charges were created.')).toBeInTheDocument()
  })

  it('cancels a pending confirmation', async () => {
    apiClient.post.mockResolvedValue(response({
      status: 'confirmation_required',
      intent: 'cancel_allocation',
      summary: 'Cancel allocation for Meena',
      message: 'This will free the bed.',
      results: [],
      result_count: 0,
      requires_confirmation: true,
    }))
    render(<AiOperationsPage />)

    fireEvent.change(screen.getByLabelText('What would you like to do?'), {
      target: { value: 'Cancel Meena allocation' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Run command' }))

    fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
    expect(screen.queryByText('Please confirm this change')).not.toBeInTheDocument()
    expect(apiClient.post).toHaveBeenCalledTimes(1)
  })

  it('shows unsupported commands and API errors', async () => {
    apiClient.post
      .mockResolvedValueOnce(response({
        status: 'unsupported',
        intent: 'unknown',
        summary: 'Command not understood',
        message: 'Try one of the example commands.',
        results: [],
        result_count: 0,
      }))
      .mockRejectedValueOnce({ response: { data: { detail: 'You do not have permission' } } })
    render(<AiOperationsPage />)

    fireEvent.change(screen.getByLabelText('What would you like to do?'), {
      target: { value: 'Delete everything' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Run command' }))
    expect(await screen.findByText('Try one of the example commands.')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Run command' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('You do not have permission')
  })
})
