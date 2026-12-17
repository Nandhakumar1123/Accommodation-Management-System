import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import { USER_ROLES } from '../auth/roles.js'
import PropertiesPage from './PropertiesPage.jsx'

const auth = vi.hoisted(() => ({ user: { role: 'Admin' } }))
vi.mock('../hooks/useAuth.js', () => ({ useAuth: () => auth }))
vi.mock('../services/apiClient.js', () => ({
  default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
}))

const building = { id: 1, name: 'North House', building_code: 'N-1', address: 'Campus', total_floors: 1, status: 'Active' }
const floor = { id: 2, building_id: 1, floor_number: 0, floor_name: 'Ground' }
const room = { id: 3, floor_id: 2, room_number: '101', room_type: 'Shared', capacity: 2, status: 'Available' }
const beds = [
  { id: 4, room_id: 3, bed_number: 'A', status: 'Available' },
  { id: 5, room_id: 3, bed_number: 'B', status: 'Available' },
]

function renderPage() {
  return render(<MemoryRouter><PropertiesPage /></MemoryRouter>)
}

function roomForm() {
  return screen.getByRole('heading', { name: 'Add room' }).closest('form')
}

async function waitForFloors() {
  await waitFor(() => expect(screen.getByLabelText('Room floor').options).toHaveLength(2))
}

function fillRoomForm({ capacity = '2', bedNumbers = 'A, B' } = {}) {
  fireEvent.change(screen.getByLabelText('Room floor'), { target: { value: '2' } })
  fireEvent.change(screen.getByLabelText('Room number'), { target: { value: '202' } })
  fireEvent.change(screen.getByLabelText('Bed capacity'), { target: { value: capacity } })
  fireEvent.change(screen.getByLabelText('Initial bed numbers'), { target: { value: bedNumbers } })
}

describe('room and bed management', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    auth.user = { role: USER_ROLES.ADMIN }
    apiClient.get.mockImplementation(url => Promise.resolve({
      data: url === '/properties/buildings'
        ? [building]
        : url === '/properties/floors'
          ? [floor]
          : url === '/properties/rooms'
            ? [room]
            : url === '/properties/beds'
              ? beds
              : [],
    }))
    apiClient.post.mockResolvedValue({ data: { id: 9 } })
    apiClient.patch.mockResolvedValue({ data: room })
    apiClient.delete.mockResolvedValue({ data: null })
  })

  it('submits the supported room payload with initial beds', async () => {
    renderPage()
    await screen.findByRole('heading', { name: 'Add room' })
    await waitForFloors()
    fillRoomForm({ capacity: '4', bedNumbers: 'A, B, C' })
    fireEvent.submit(roomForm())

    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/properties/rooms', {
      floor_id: 2,
      room_number: '202',
      room_type: 'Single',
      capacity: 4,
      bed_numbers: ['A', 'B', 'C'],
      amenities: [],
      gender_policy: 'Unrestricted',
      status: 'Available',
    }))
  })

  it.each([
    ['A', 'at least two'],
    ['A, A', 'unique'],
    ['A, B, C', 'cannot exceed room capacity'],
  ])('blocks invalid initial bed numbers (%s)', async (bedNumbers, message) => {
    renderPage()
    await screen.findByRole('heading', { name: 'Add room' })
    await waitForFloors()
    fillRoomForm({ capacity: '2', bedNumbers })
    fireEvent.submit(roomForm())

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(apiClient.post).not.toHaveBeenCalled()
  })

  it('shows backend validation details', async () => {
    apiClient.post.mockRejectedValue({
      response: { data: { detail: [{ msg: 'Room capacity must be between 2 and 4 beds' }] } },
    })
    renderPage()
    await screen.findByRole('heading', { name: 'Add room' })
    await waitForFloors()
    fillRoomForm()
    fireEvent.submit(roomForm())

    expect(await screen.findByRole('alert')).toHaveTextContent('Room capacity must be between 2 and 4 beds')
  })

  it('disables adding a floor when the configured floor numbers are already in use', async () => {
    renderPage()
    await screen.findByRole('heading', { name: 'Add floor' })
    fireEvent.change(screen.getByLabelText('Building for floor'), { target: { value: '1' } })

    expect(await screen.findByText('All numbered floors for this building are already configured.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add floor' })).toBeDisabled()
    expect(apiClient.post).not.toHaveBeenCalled()
  })

  it('suggests the next available floor number and submits it', async () => {
    apiClient.get.mockImplementation(url => Promise.resolve({
      data: url === '/properties/buildings'
        ? [{ ...building, total_floors: 2 }]
        : url === '/properties/floors'
          ? [floor]
          : url === '/properties/rooms'
            ? [room]
            : beds,
    }))
    renderPage()
    await screen.findByRole('heading', { name: 'Add floor' })
    fireEvent.change(screen.getByLabelText('Building for floor'), { target: { value: '1' } })
    expect(await screen.findByLabelText('Floor number')).toHaveValue(1)
    expect(screen.getByLabelText('Floor number')).toHaveAttribute('max', '1')
    fireEvent.submit(screen.getByRole('heading', { name: 'Add floor' }).closest('form'))

    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/properties/floors', {
      building_id: 1,
      floor_number: 1,
      floor_name: 'N-1_1',
    }))
  })

  it('updates the suggested number and name when switching buildings', async () => {
    const buildings = [
      { ...building, total_floors: 2 },
      { ...building, id: 2, name: 'Ground House', building_code: 'GRD', total_floors: 7 },
    ]
    const otherBuildingFloors = [0, 1, 2].map((floor_number, index) => ({
      id: index + 10,
      building_id: 2,
      floor_number,
      floor_name: `Grd_${floor_number}`,
    }))
    apiClient.get.mockImplementation((url, config) => Promise.resolve({
      data: url === '/properties/buildings'
        ? buildings
        : url === '/properties/floors'
          ? config?.params?.building_id === '1' || config?.params?.building_id === 1
            ? [floor]
            : config?.params?.building_id === '2' || config?.params?.building_id === 2
              ? otherBuildingFloors
              : [floor, ...otherBuildingFloors]
          : url === '/properties/rooms'
            ? [room]
            : beds,
    }))
    renderPage()
    await screen.findByRole('heading', { name: 'Add floor' })
    fireEvent.change(screen.getByLabelText('Building for floor'), { target: { value: '1' } })
    expect(await screen.findByLabelText('Floor number')).toHaveValue(1)
    expect(screen.getByLabelText('Floor number')).toHaveAttribute('max', '1')

    fireEvent.change(screen.getByLabelText('Building for floor'), { target: { value: '2' } })
    await waitFor(() => expect(screen.getByLabelText('Floor number')).toHaveValue(3))
    expect(screen.getByLabelText('Floor number')).toHaveAttribute('max', '6')
    expect(screen.getByLabelText('Floor name')).toHaveValue('Grd_3')

    fireEvent.change(screen.getByLabelText('Floor number'), { target: { value: '06' } })
    expect(screen.getByLabelText('Floor name')).toHaveValue('Grd_6')
    fireEvent.submit(screen.getByRole('heading', { name: 'Add floor' }).closest('form'))

    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/properties/floors', {
      building_id: 2,
      floor_number: 6,
      floor_name: 'Grd_6',
    }))
  })

  it.each([
    ['0', 'That floor number already exists in this building.'],
    ['6', 'Floor number must be between 0 and 1 for this building.'],
  ])('shows an application validation message for invalid floor number %s', async (number, message) => {
    apiClient.get.mockImplementation(url => Promise.resolve({
      data: url === '/properties/buildings'
        ? [{ ...building, total_floors: 2 }]
        : url === '/properties/floors'
          ? [floor]
          : url === '/properties/rooms'
            ? [room]
            : beds,
    }))
    renderPage()
    await screen.findByRole('heading', { name: 'Add floor' })
    fireEvent.change(screen.getByLabelText('Building for floor'), { target: { value: '1' } })
    const floorNumberInput = await screen.findByLabelText('Floor number')
    fireEvent.change(floorNumberInput, { target: { value: number } })
    fireEvent.submit(screen.getByRole('heading', { name: 'Add floor' }).closest('form'))

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(apiClient.post).not.toHaveBeenCalled()
  })

  it('does not impose a zero maximum when the configured count is missing', async () => {
    apiClient.get.mockImplementation(url => Promise.resolve({
      data: url === '/properties/buildings'
        ? [{ ...building, total_floors: undefined }]
        : url === '/properties/floors'
          ? [floor]
          : url === '/properties/rooms'
            ? [room]
            : beds,
    }))
    apiClient.post.mockRejectedValue({
      response: { data: { detail: 'Could not verify the configured floor count.' } },
    })
    renderPage()
    await screen.findByRole('heading', { name: 'Add floor' })
    fireEvent.change(screen.getByLabelText('Building for floor'), { target: { value: '1' } })
    const floorNumberInput = await screen.findByLabelText('Floor number')
    expect(floorNumberInput).not.toHaveAttribute('max')
    expect(floorNumberInput).toBeEnabled()
    fireEvent.change(floorNumberInput, { target: { value: '6' } })
    fireEvent.submit(screen.getByRole('heading', { name: 'Add floor' }).closest('form'))

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not verify the configured floor count.')
  })

  it('offers only valid capacities when editing and disables deletion at two beds', async () => {
    renderPage()
    fireEvent.click(await screen.findByRole('button', { name: '101 · Shared (2)' }))
    expect(await screen.findByText('Registered beds: 2 of 2. A room must retain at least 2 beds.')).toBeInTheDocument()

    const deleteBed = screen.getByRole('button', { name: 'Delete bed A' })
    expect(deleteBed).toBeDisabled()

    const capacity = screen.getByLabelText('Capacity for room 101')
    expect(Array.from(capacity.options).map(option => option.value)).toEqual(['2', '3', '4'])
    fireEvent.change(capacity, { target: { value: '4' } })
    await waitFor(() => expect(apiClient.patch).toHaveBeenCalledWith('/properties/rooms/3', { capacity: 4 }))
  })
})
