import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import { USER_ROLES } from '../auth/roles.js'
import { RentConfigurationPage } from './BillingPages.jsx'
import { AdditionalChargePage, BillingDashboardPage, PaymentManagementPage, ResidentBillingPage } from './BillingAdvancedPages.jsx'

const auth = vi.hoisted(() => ({ user: { role: 'Admin' } }))
vi.mock('../hooks/useAuth.js', () => ({ useAuth: () => auth }))
vi.mock('../services/apiClient.js', () => ({ default: { get: vi.fn(), post: vi.fn(), delete: vi.fn() } }))

const resident = { id: 1, employee_id: 'EMP-1', user: { full_name: 'Asha Resident' } }
const charge = {
  id: 9, resident_id: 1, resident_name: 'Asha Resident', allocation_id: 4, charge_type: 'Water',
  description: 'Water usage', amount: '100.00', amount_paid: '0.00', outstanding_amount: '100.00',
  billing_month: 12, billing_year: 2026, due_date: '2026-12-31', status: 'Pending',
}
const statement = {
  resident_id: 1, resident_name: 'Asha Resident', employee_id: 'EMP-1', total_billed: '100.00',
  total_completed_payments: '0.00', outstanding_balance: '100.00', overdue_amount: '0.00',
  charges: { items: [charge] }, payments: { items: [] },
}
function route(path, element) {
  return render(<MemoryRouter initialEntries={[path]}><Routes><Route path="*" element={element}/></Routes></MemoryRouter>)
}

describe('billing pages', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    auth.user = { role: USER_ROLES.ADMIN }
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })

  it('shows dashboard financial metrics and restricts rent generation to staff', async () => {
    apiClient.get.mockImplementation(url => Promise.resolve({ data:
      url === '/billing/buildings' ? [] :
        url === '/billing/summary' ? { total_billed: '500.00', total_completed_payments: '200.00', outstanding_balance: '300.00', overdue_amount: '50.00', residents_with_balance: 2 } :
          { items: [] },
    }))
    apiClient.post.mockResolvedValue({ data: { created_count: 1, skipped_count: 0, failed_count: 0 } })
    route('/billing', <BillingDashboardPage/>)
    expect(await screen.findByText('Billing dashboard')).toBeInTheDocument()
    expect(await screen.findByText('Residents with balance')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Generate rent charges' })).toBeEnabled()
    fireEvent.submit(screen.getByRole('button', { name: 'Generate rent charges' }).closest('form'))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/billing/charges/generate-rent', expect.any(Object)))
  })

  it('creates an effective-dated rent configuration from the configuration form', async () => {
    apiClient.get.mockImplementation(url => Promise.resolve({ data:
      url === '/billing/buildings' ? [{ id: 2, name: 'North House' }] :
        url === '/billing/managers' || url === '/billing/manager-assignments' ? [] :
          { items: [], total: 0 },
    }))
    apiClient.post.mockResolvedValue({ data: { id: 1 } })
    route('/billing/rent-configurations', <RentConfigurationPage/>)
    fireEvent.change((await screen.findAllByLabelText('Building'))[0], { target: { value: '2' } })
    fireEvent.change(screen.getByLabelText('Monthly rent'), { target: { value: '1250.00' } })
    fireEvent.change(screen.getByLabelText('Effective from'), { target: { value: '2026-12-01' } })
    fireEvent.submit(screen.getByRole('button', { name: 'Add rate' }).closest('form'))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/billing/rent-configurations', expect.objectContaining({ building_id: 2, monthly_rent: '1250.00' })))
  })

  it('creates an additional charge after confirmation and reports success', async () => {
    apiClient.get.mockImplementation(url => Promise.resolve({ data: url === '/billing/eligible-residents' ? { items: [resident] } : [{ id: 4, status: 'Active', building_name: 'North House', room_number: 'G01', check_in_date: '2026-11-01' }] }))
    apiClient.post.mockResolvedValue({ data: { id: 20 } })
    route('/billing/charges/new', <AdditionalChargePage/>)
    fireEvent.change(await screen.findByLabelText('Resident'), { target: { value: '1' } })
    fireEvent.change(await screen.findByLabelText('Allocation'), { target: { value: '4' } })
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '75.00' } })
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Water usage' } })
    fireEvent.submit(screen.getByRole('button', { name: 'Create charge' }).closest('form'))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/billing/charges', expect.objectContaining({ resident_id: 1, allocation_id: 4, amount: '75.00' })))
    expect(await screen.findByRole('status')).toHaveTextContent('Charge 20 created successfully.')
  })

  it('records a payment against an outstanding charge and displays history', async () => {
    apiClient.get.mockImplementation(url => Promise.resolve({ data:
      url === '/billing/eligible-residents' ? { items: [resident] } :
        url.includes('/charges') ? { items: [charge] } :
          { items: [] },
    }))
    apiClient.post.mockResolvedValue({ data: { id: 12, status: 'Completed' } })
    route('/billing/payments/new', <PaymentManagementPage/>)
    fireEvent.change(await screen.findByLabelText('Resident'), { target: { value: '1' } })
    fireEvent.change(await screen.findByLabelText('Outstanding charge'), { target: { value: '9' } })
    expect(screen.getByLabelText('Amount')).toHaveValue(100)
    fireEvent.submit(screen.getByRole('button', { name: 'Record payment' }).closest('form'))
    await waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/billing/payments', expect.objectContaining({ resident_id: 1, charge_id: 9, amount: '100.00' })))
    expect(await screen.findByRole('status')).toHaveTextContent('Payment 12 recorded as Completed.')
  })

  it('loads the resident-only statement endpoint and renders empty payment history', async () => {
    auth.user = { role: USER_ROLES.RESIDENT }
    apiClient.get.mockResolvedValue({ data: statement })
    route('/billing/my', <ResidentBillingPage/>)
    expect(await screen.findByRole('heading', { name: 'Asha Resident' })).toBeInTheDocument()
    expect(apiClient.get).toHaveBeenCalledWith('/billing/my-statement', expect.any(Object))
    expect(screen.getByText('No payments in this billing period.')).toBeInTheDocument()
  })

  it('hides staff billing actions from Residents', async () => {
    auth.user = { role: USER_ROLES.RESIDENT }
    apiClient.get.mockResolvedValue({ data: statement })
    route('/billing', <BillingDashboardPage/>)
    expect(await screen.findByRole('heading', { name: 'Asha Resident' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Generate rent charges' })).not.toBeInTheDocument()
    expect(apiClient.get).toHaveBeenCalledWith('/billing/my-statement', expect.any(Object))
  })

  it('shows loading and API error states on resident statements', async () => {
    auth.user = { role: USER_ROLES.RESIDENT }
    let rejectStatement
    apiClient.get.mockReturnValue(new Promise((_, reject) => { rejectStatement = reject }))
    route('/billing/my', <ResidentBillingPage/>)
    expect(screen.getByRole('status')).toHaveTextContent('Loading statement')
    rejectStatement({ response: { data: { detail: 'Billing service unavailable' } } })
    expect(await screen.findByRole('alert')).toHaveTextContent('Billing service unavailable')
  })
})
