import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import ReportsAnalyticsPage from './ReportsAnalyticsPage.jsx'

vi.mock('../services/apiClient.js', () => ({ default: { get: vi.fn() } }))

const occupancy = {
  summary: { total_bed_capacity: 3, occupied_beds: 1, available_beds: 2, unavailable_beds: 0, occupancy_percentage: 33.33, as_of_date: '2025-01-31' },
  historical: [{ month: '2025-01', total_bed_capacity: 3, occupied_beds: 1, occupancy_percentage: 33.33, kind: 'actual' }],
  buildings: [{ building_id: 1, building_name: 'North House', total_bed_capacity: 3, occupied_beds: 1, available_beds: 2, occupancy_percentage: 33.33 }],
}

describe('ReportsAnalyticsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.spyOn(window, 'print').mockImplementation(() => {})
    apiClient.get.mockImplementation(url => Promise.resolve({
      data: url === '/billing/buildings' ? [{ id: 1, name: 'North House' }] : occupancy,
    }))
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('renders the occupancy report and property filter', async () => {
    render(<ReportsAnalyticsPage/>)

    await screen.findByRole('table')
    expect(screen.getAllByText('North House').length).toBeGreaterThan(0)
    expect(screen.getAllByText(/33\.33/).length).toBeGreaterThan(0)
    expect(screen.getByRole('combobox', { name: 'Property filter' })).toHaveTextContent('North House')
    expect(screen.getByRole('heading', { name: 'Reports & analytics' })).toBeInTheDocument()
  })

  it('applies date and property filters to report requests', async () => {
    render(<ReportsAnalyticsPage/>)
    await screen.findByRole('table')
    fireEvent.change(screen.getByLabelText('Start date'), { target: { value: '2025-01-01' } })
    fireEvent.change(screen.getByLabelText('End date'), { target: { value: '2025-01-31' } })
    fireEvent.change(screen.getByLabelText('Property filter'), { target: { value: '1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply filters' }))

    await waitFor(() => expect(apiClient.get).toHaveBeenCalledWith('/reports/occupancy', {
      params: { start_date: '2025-01-01', end_date: '2025-01-31', building_id: '1' },
    }))
  })

  it('shows loading and empty states', async () => {
    let resolveReport
    apiClient.get.mockImplementation(url => {
      if (url === '/billing/buildings') return Promise.resolve({ data: [] })
      return new Promise(resolve => { resolveReport = resolve })
    })
    render(<ReportsAnalyticsPage/>)
    expect(screen.getByRole('status')).toHaveTextContent('Loading report')
    resolveReport({ data: { ...occupancy, historical: [], buildings: [] } })
    expect(await screen.findByText('No occupancy history is available for this period.')).toBeInTheDocument()
    expect(screen.getByText('No properties are available for this filter.')).toBeInTheDocument()
  })

  it('switches reports and renders the selected report data', async () => {
    apiClient.get.mockImplementation(url => {
      if (url === '/billing/buildings') return Promise.resolve({ data: [] })
      if (url === '/reports/financial') return Promise.resolve({ data: {
        summary: { rent_collected: '125.00', outstanding_amount: '40.00', overdue_amount: '10.00', charge_count: 2, payment_count: 1 },
        charges: [], payments: [], property_revenue: [],
        monthly_rent_collections: [{ month: '2025-01', amount: '125.00' }],
      } })
      return Promise.resolve({ data: occupancy })
    })
    render(<ReportsAnalyticsPage/>)
    fireEvent.click(screen.getByRole('button', { name: 'Financial' }))

    expect((await screen.findAllByText(/125\.00/)).length).toBeGreaterThan(0)
    expect(screen.getByRole('heading', { name: 'Monthly rent collected' })).toBeInTheDocument()
    expect(screen.getByLabelText('Payment status')).toBeInTheDocument()
  })

  it('shows report errors and offers PDF and Excel export actions', async () => {
    apiClient.get.mockImplementation(url => url === '/billing/buildings'
      ? Promise.resolve({ data: [] })
      : Promise.reject({ response: { data: { detail: 'Report unavailable' } } }))
    render(<ReportsAnalyticsPage/>)

    expect(await screen.findByRole('alert')).toHaveTextContent('Report unavailable')
    fireEvent.click(screen.getByRole('button', { name: 'Export PDF' }))
    expect(window.print).toHaveBeenCalledOnce()
    expect(screen.getByRole('button', { name: 'Export Excel' })).toBeInTheDocument()
  })

  it('exports the currently selected report as an Excel workbook', async () => {
    vi.stubGlobal('URL', { createObjectURL: vi.fn(() => 'blob:report'), revokeObjectURL: vi.fn() })
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    render(<ReportsAnalyticsPage/>)
    await screen.findByRole('table')
    fireEvent.change(screen.getByLabelText('Start date'), { target: { value: '2025-02-01' } })
    fireEvent.change(screen.getByLabelText('End date'), { target: { value: '2025-02-28' } })
    fireEvent.change(screen.getByLabelText('Property filter'), { target: { value: '1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply filters' }))
    await waitFor(() => expect(apiClient.get).toHaveBeenCalledWith('/reports/occupancy', {
      params: { start_date: '2025-02-01', end_date: '2025-02-28', building_id: '1' },
    }))
    fireEvent.click(screen.getByRole('button', { name: 'Export Excel' }))

    await waitFor(() => expect(apiClient.get).toHaveBeenCalledWith(
      '/reports/occupancy/export.xlsx',
      {
        params: { start_date: '2025-02-01', end_date: '2025-02-28', building_id: '1' },
        responseType: 'blob',
      },
    ))
  })
})
