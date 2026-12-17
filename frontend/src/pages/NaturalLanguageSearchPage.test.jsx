import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import NaturalLanguageSearchPage from './NaturalLanguageSearchPage.jsx'

vi.mock('../services/apiClient.js', () => ({
  default: { post: vi.fn() },
}))

const result = {
  bed_id: 7,
  building_name: 'North House',
  room_type: 'Single',
  monthly_rent: '7200.00',
}

function response(overrides = {}) {
  return {
    data: {
      original_query: 'Show available beds in North House under 8000',
      intent: 'available_beds',
      filters: { building_name: 'North House', rent_limit: '8000', room_type: null },
      explanation: 'Showing beds that match the requested filters.',
      results: [result],
      result_count: 21,
      results_returned: 1,
      page: 1,
      page_size: 20,
      pages: 2,
      ...overrides,
    },
  }
}

describe('natural language search page', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('submits a plain-language query and displays interpretation and results', async () => {
    apiClient.post.mockResolvedValue(response())
    render(<NaturalLanguageSearchPage />)

    fireEvent.change(screen.getByLabelText('What would you like to find?'), {
      target: { value: 'Show available beds in North House under 8000' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))

    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith(
      '/search/natural-language',
      { query: 'Show available beds in North House under 8000', page: 1, page_size: 20 },
    ))
    expect(await screen.findByText('Showing beds that match the requested filters.')).toBeInTheDocument()
    expect(screen.getAllByText('North House')).toHaveLength(2)
    expect(screen.getByText('7200.00')).toBeInTheDocument()
    expect(screen.getByText('21 results')).toBeInTheDocument()
  })

  it('shows loading and handles pagination', async () => {
    let resolveSearch
    apiClient.post.mockReturnValue(new Promise(resolve => { resolveSearch = resolve }))
    render(<NaturalLanguageSearchPage />)

    fireEvent.change(screen.getByLabelText('What would you like to find?'), {
      target: { value: 'Find vacant single-sharing rooms' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))
    expect(screen.getByRole('status')).toHaveTextContent('Interpreting your query')
    resolveSearch(response())
    await screen.findByText('Page 1 of 2')
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(apiClient.post).toHaveBeenLastCalledWith(
      '/search/natural-language',
      { query: 'Find vacant single-sharing rooms', page: 2, page_size: 20 },
    ))
  })

  it('fills an example query and shows an empty state', async () => {
    apiClient.post.mockResolvedValue(response({ results: [], result_count: 0, pages: 0 }))
    render(<NaturalLanguageSearchPage />)

    fireEvent.click(screen.getByRole('button', { name: 'Which buildings have the highest occupancy?' }))
    expect(screen.getByLabelText('What would you like to find?')).toHaveValue(
      'Which buildings have the highest occupancy?',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))
    expect(await screen.findByText(/No matching results/)).toBeInTheDocument()
  })

  it('shows API errors', async () => {
    apiClient.post.mockRejectedValue({
      response: { data: { detail: 'Search is temporarily unavailable' } },
    })
    render(<NaturalLanguageSearchPage />)

    fireEvent.change(screen.getByLabelText('What would you like to find?'), {
      target: { value: 'Find vacant single-sharing rooms' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Search is temporarily unavailable')
  })
})
