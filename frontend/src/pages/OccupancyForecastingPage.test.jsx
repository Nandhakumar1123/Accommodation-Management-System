import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import OccupancyForecastingPage from './OccupancyForecastingPage.jsx'

vi.mock('../services/apiClient.js', () => ({
  default: { get: vi.fn() },
}))

const summary = {
  as_of_date: '2026-12-14',
  total_bed_capacity: 10,
  currently_occupied_beds: 6,
  available_beds: 3,
  unavailable_beds: 1,
  occupancy_percentage: 60,
  properties: [],
}

const forecast = {
  history_start: '2026-01-01',
  history_end: '2026-12-14',
  forecast_method: 'Simple moving average of the three most recent actual occupancy percentages.',
  historical: [
    { month: '2026-10', snapshot_date: '2026-10-31', total_bed_capacity: 10, occupied_beds: 4, occupancy_percentage: 40, kind: 'actual' },
    { month: '2026-11', snapshot_date: '2026-11-30', total_bed_capacity: 10, occupied_beds: 5, occupancy_percentage: 50, kind: 'actual' },
  ],
  forecast: [
    { month: '2027-01', total_bed_capacity: 10, estimated_occupied_beds: 5, occupancy_percentage: 50, kind: 'predicted', method: 'Simple moving average.' },
    { month: '2027-02', total_bed_capacity: 10, estimated_occupied_beds: 5, occupancy_percentage: 50, kind: 'predicted', method: 'Simple moving average.' },
    { month: '2027-03', total_bed_capacity: 10, estimated_occupied_beds: 5, occupancy_percentage: 50, kind: 'predicted', method: 'Simple moving average.' },
  ],
  property_comparisons: [
    {
      building_id: 1,
      building_name: 'North House',
      total_bed_capacity: 5,
      occupied_beds: 3,
      available_beds: 2,
      unavailable_beds: 0,
      occupancy_percentage: 60,
      historical: [],
      forecast: [],
    },
  ],
}

describe('OccupancyForecastingPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    apiClient.get.mockImplementation(path => Promise.resolve({
      data: path.endsWith('/summary') ? summary : forecast,
    }))
  })

  it('renders summary metrics, property comparison and actual versus predicted chart data', async () => {
    render(<OccupancyForecastingPage />)

    expect(await screen.findByRole('heading', { name: 'Occupancy forecasting' })).toBeInTheDocument()
    expect(screen.getByText('Total bed capacity')).toBeInTheDocument()
    expect(screen.getByText('Occupied beds')).toBeInTheDocument()
    expect(screen.getByText('Available beds')).toBeInTheDocument()
    expect(screen.getByText('60%')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Historical monthly occupancy' })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Three-month occupancy forecast' })).toBeInTheDocument()
    expect(screen.getByTestId('historical-occupancy-line')).toHaveAttribute('data-values', '40,50')
    expect(screen.getByTestId('forecast-occupancy-line')).toHaveAttribute('data-values', '50,50,50')
    expect(screen.getByText('North House')).toBeInTheDocument()
    expect(screen.getByText((_, element) => element?.tagName === 'LI' && element.textContent.includes('2027-03') && element.textContent.includes('50% predicted'))).toBeInTheDocument()
  })

  it('shows a loading state while both APIs are pending', () => {
    apiClient.get.mockReturnValue(new Promise(() => {}))

    render(<OccupancyForecastingPage />)

    expect(screen.getByRole('status')).toHaveTextContent('Loading occupancy analytics')
  })

  it('shows an empty-capacity message and handles unavailable forecast values', async () => {
    apiClient.get.mockImplementation(path => Promise.resolve({
      data: path.endsWith('/summary')
        ? { ...summary, total_bed_capacity: 0, currently_occupied_beds: 0, available_beds: 0, unavailable_beds: 0, occupancy_percentage: 0 }
        : { ...forecast, forecast: forecast.forecast.map(point => ({ ...point, occupancy_percentage: null, estimated_occupied_beds: null })) },
    }))

    render(<OccupancyForecastingPage />)

    expect(await screen.findByText(/No active beds are registered yet/)).toBeInTheDocument()
    expect(screen.getByText((_, element) => element?.tagName === 'LI' && element.textContent.includes('2027-01') && element.textContent.includes('Unavailable'))).toBeInTheDocument()
  })

  it('shows API errors instead of rendering incomplete analytics', async () => {
    apiClient.get.mockRejectedValue({ response: { data: { detail: 'Occupancy service unavailable' } } })

    render(<OccupancyForecastingPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Occupancy service unavailable')
  })
})
