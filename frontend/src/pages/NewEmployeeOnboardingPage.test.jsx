import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import NewEmployeeOnboardingPage from './NewEmployeeOnboardingPage.jsx'

vi.mock('../hooks/useAuth.js', () => ({ useAuth: () => ({ user: { role: 'Admin' } }) }))
vi.mock('../services/apiClient.js', () => ({ default: { get: vi.fn(), post: vi.fn() } }))

const recommendation = {
  bed_id: 9, bed_number: 'B-9', building_id: 2, building_name: 'North', floor_id: 1,
  floor_name: 'Floor 1', floor_number: 1, room_id: 4, room_number: '101', room_type: 'Double',
  capacity: 2, occupied_beds: 0, monthly_rent: '900.00', score: 90,
  explanation: ['Available bed meets room policy.'], preference_mismatches: [],
  score_breakdown: [{ criterion: 'occupancy', points_awarded: 15, points_possible: 15, explanation: 'Eligible.' }],
}

describe('new employee bed onboarding', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    apiClient.get.mockImplementation(url => Promise.resolve({ data: url === '/billing/buildings'
      ? [{ id: 2, name: 'North' }]
      : [{ id: 7, full_name: 'Asha Employee', employee_id: 'EMP-7' }] }))
  })

  it('recommends a bed and requires explicit staff confirmation to onboard', async () => {
    apiClient.post.mockImplementation(url => Promise.resolve({ data: url === '/recommendations/onboarding-beds'
      ? { recommendations: [recommendation] }
      : {} }))
    render(<NewEmployeeOnboardingPage />)
    fireEvent.change(await screen.findByLabelText('Building'), { target: { value: '2' } })
    expect(await screen.findByRole('option', { name: 'Asha Employee · EMP-7' })).toBeInTheDocument()
    expect(apiClient.get).toHaveBeenCalledWith('/residents/eligible-users', { params: { building_id: 2 } })
    fireEvent.change(await screen.findByLabelText('Eligible employee'), { target: { value: '7' } })
    fireEvent.change(screen.getByLabelText('Gender for accommodation policy'), { target: { value: 'Female' } })
    fireEvent.click(screen.getByRole('button', { name: 'Find recommended beds' }))
    expect(await screen.findByText(/North · Floor 1 · Room 101 · Bed B-9/)).toBeInTheDocument()
    expect(apiClient.post).toHaveBeenCalledWith('/recommendations/onboarding-beds', expect.objectContaining({ user_id: 7, building_id: 2, gender: 'Female' }))
    fireEvent.click(screen.getByRole('button', { name: 'Select this bed' }))
    expect(await screen.findByRole('heading', { name: 'Confirm onboarding for selected bed' })).toBeInTheDocument()
    expect(apiClient.post).toHaveBeenCalledTimes(1)
  })

  it('submits the selected employee and bed together on confirmation', async () => {
    apiClient.post.mockImplementation(url => Promise.resolve({ data: url === '/recommendations/onboarding-beds'
      ? { recommendations: [recommendation] }
      : { resident: {}, allocation: {} } }))
    render(<NewEmployeeOnboardingPage />)
    fireEvent.change(await screen.findByLabelText('Building'), { target: { value: '2' } })
    fireEvent.change(await screen.findByLabelText('Eligible employee'), { target: { value: '7' } })
    fireEvent.change(screen.getByLabelText('Gender for accommodation policy'), { target: { value: 'Female' } })
    fireEvent.click(screen.getByRole('button', { name: 'Find recommended beds' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Select this bed' }))
    for (const [label, value] of Object.entries({
      'Employee ID': 'EMP-7', 'Phone number': '+919876543210', Department: 'Operations',
      Designation: 'Engineer', 'Emergency contact name': 'Contact', 'Emergency contact number': '+919876543211', Address: 'Campus',
    })) fireEvent.change(screen.getByLabelText(label), { target: { value } })
    fireEvent.change(screen.getByLabelText('Date of joining'), { target: { value: '2026-01-01' } })
    fireEvent.change(screen.getByLabelText('Expected check-out date'), { target: { value: '2027-01-01' } })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm onboarding and allocation' }))
    await waitFor(() => expect(apiClient.post).toHaveBeenLastCalledWith('/residents/onboard-with-allocation', expect.objectContaining({ user_id: 7, building_id: 2, bed_id: 9, employee_id: 'EMP-7' })))
  })
})
