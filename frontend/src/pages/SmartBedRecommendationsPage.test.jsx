import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import { USER_ROLES } from '../auth/roles.js'
import SmartBedRecommendationsPage from './SmartBedRecommendationsPage.jsx'

const auth = vi.hoisted(() => ({ user: { role: 'Admin' } }))
vi.mock('../hooks/useAuth.js', () => ({ useAuth: () => auth }))
vi.mock('../services/apiClient.js', () => ({
  default: { get: vi.fn(), post: vi.fn() },
}))

const recommendation = {
  bed_id: 7,
  bed_number: 'B-1',
  building_id: 2,
  building_name: 'North House',
  floor_id: 3,
  floor_name: 'First Floor',
  floor_number: 1,
  room_id: 4,
  room_number: '101',
  room_type: 'Single',
  capacity: 2,
  occupied_beds: 0,
  monthly_rent: '1000.00',
  score: 100,
  explanation: ['Available bed in a 2-capacity room with 0 active occupant(s).'],
  preference_mismatches: [],
  score_breakdown: [{ criterion: 'occupancy', points_awarded: 15, points_possible: 15, explanation: 'Eligible.' }],
}

function renderPage() {
  return render(<SmartBedRecommendationsPage/>)
}

describe('smart bed recommendations page', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    auth.user = { role: USER_ROLES.ADMIN }
    apiClient.get.mockImplementation(url => Promise.resolve({
      data: url === '/recommendations/residents'
        ? [{ id: 11, employee_id: 'EMP-11', full_name: 'Asha Resident' }]
        : url === '/billing/buildings'
          ? [{ id: 2, name: 'North House' }]
          : { items: [{ id: 11 }] },
    }))
  })

  it('submits preferences and renders scored recommendations', async () => {
    apiClient.post.mockResolvedValue({
      data: { resident_id: 11, check_in_date: '2026-12-13', recommendations: [recommendation] },
    })
    renderPage()

    fireEvent.change(await screen.findByLabelText('Preferred building'), { target: { value: '2' } })
    fireEvent.change(await screen.findByLabelText('Resident'), { target: { value: '11' } })
    fireEvent.change(screen.getByLabelText('Preferred room type'), { target: { value: 'Single' } })
    fireEvent.change(screen.getByLabelText('Monthly rent budget'), { target: { value: '1200.00' } })
    fireEvent.change(screen.getByLabelText('Preferred amenities'), { target: { value: 'WiFi, Desk' } })
    fireEvent.submit(screen.getByRole('button', { name: 'Find recommended beds' }).closest('form'))

    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/recommendations/beds', {
      resident_id: 11,
      preferred_building_id: 2,
      preferred_room_type: 'Single',
      monthly_budget: '1200.00',
      preferred_amenities: ['WiFi', 'Desk'],
    }))
    expect(await screen.findByText(/North House → First Floor → Room 101 → Bed B-1/)).toBeInTheDocument()
    expect(screen.getByText('100/100')).toBeInTheDocument()
    expect(screen.getByText('Score breakdown')).toBeInTheDocument()
  })

  it('shows a loading state while recommendation search is pending', async () => {
    let resolveSearch
    apiClient.post.mockReturnValue(new Promise(resolve => { resolveSearch = resolve }))
    renderPage()
    fireEvent.change(await screen.findByLabelText('Resident'), { target: { value: '11' } })
    fireEvent.click(screen.getByRole('button', { name: 'Find recommended beds' }))

    expect(await screen.findByRole('status')).toHaveTextContent('Comparing eligible beds')
    resolveSearch({ data: { resident_id: 11, check_in_date: '2026-12-13', recommendations: [recommendation] } })
    expect(await screen.findByText('100/100')).toBeInTheDocument()
  })

  it('renders recommendation errors', async () => {
    apiClient.post.mockRejectedValue({ response: { data: { detail: 'No eligible building access' } } })
    renderPage()
    fireEvent.change(await screen.findByLabelText('Resident'), { target: { value: '11' } })
    fireEvent.click(screen.getByRole('button', { name: 'Find recommended beds' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('No eligible building access')
  })

  it('shows the empty recommendation state', async () => {
    apiClient.post.mockResolvedValue({
      data: { resident_id: 11, check_in_date: '2026-12-13', recommendations: [], message: 'No eligible beds.' },
    })
    renderPage()
    fireEvent.change(await screen.findByLabelText('Resident'), { target: { value: '11' } })
    fireEvent.click(screen.getByRole('button', { name: 'Find recommended beds' }))
    expect(await screen.findByText('No eligible beds.')).toHaveAttribute('role', 'status')
  })

  it('hides resident selection and sends only the signed-in resident profile', async () => {
    auth.user = { role: USER_ROLES.RESIDENT }
    apiClient.post.mockResolvedValue({
      data: { resident_id: 12, check_in_date: '2026-12-13', recommendations: [] },
    })
    apiClient.get.mockResolvedValue({ data: { items: [{ id: 12 }] } })
    renderPage()

    expect(await screen.findByText('Recommendations will be requested for your resident profile only.')).toBeInTheDocument()
    expect(screen.queryByLabelText('Resident')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Find recommended beds' }))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/recommendations/beds', { resident_id: 12 }))
  })
})
