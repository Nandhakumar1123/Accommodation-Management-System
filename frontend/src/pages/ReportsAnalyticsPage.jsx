import { useEffect, useMemo, useState } from 'react'
import apiClient from '../services/apiClient.js'

const field = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm'
const now = new Date()
const today = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
const defaultFilters = { start_date: `${today.slice(0, 4)}-01-01`, end_date: today }
const reportOptions = [
  { id: 'occupancy', label: 'Occupancy' },
  { id: 'residents', label: 'Residents' },
  { id: 'financial', label: 'Financial' },
  { id: 'maintenance', label: 'Maintenance' },
]
const money = value => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(Number(value || 0))
const displayDate = value => value ? new Date(value).toLocaleDateString() : '—'
const errorText = error => {
  const detail = error.response?.data?.detail
  return Array.isArray(detail) ? detail.map(item => item.msg).join(', ') : detail || 'Could not load the report.'
}

function Metric({ label, value }) {
  return <article className="rounded-xl border border-slate-200 bg-white p-5"><p className="text-sm text-slate-500">{label}</p><p className="mt-2 text-2xl font-bold">{value}</p></article>
}

function DataTable({ title, headers, rows, empty }) {
  return <section className="overflow-hidden rounded-xl border border-slate-200 bg-white">
    <h2 className="px-5 pt-5 font-bold">{title}</h2>
    {!rows.length ? <p className="p-5 text-sm text-slate-500">{empty}</p> : <div className="mt-3 overflow-x-auto"><table className="w-full min-w-[640px] text-left text-sm"><thead className="bg-slate-50 text-xs uppercase text-slate-500"><tr>{headers.map(header => <th className="px-4 py-3" key={header}>{header}</th>)}</tr></thead><tbody className="divide-y divide-slate-100">{rows}</tbody></table></div>}
  </section>
}

function OccupancyReportView({ report }) {
  const points = report.historical.filter(point => point.total_bed_capacity > 0)
  const coordinates = points.map((point, index) => {
    const x = points.length < 2 ? 300 : 24 + index * 552 / (points.length - 1)
    return `${x},${176 - point.occupancy_percentage * 1.5}`
  })
  return <>
    <section aria-label="Occupancy summary" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Metric label="Total capacity" value={report.summary.total_bed_capacity}/>
      <Metric label="Occupied beds" value={report.summary.occupied_beds}/>
      <Metric label="Available beds" value={report.summary.available_beds}/>
      <Metric label="Occupancy" value={`${report.summary.occupancy_percentage}%`}/>
    </section>
    <section className="rounded-xl border bg-white p-5">
      <h2 className="font-bold">Monthly occupancy trend</h2>
      {points.length ? <svg className="mt-3 h-48 w-full" role="img" aria-label="Historical occupancy chart" viewBox="0 0 600 200"><polyline fill="none" points={coordinates.join(' ')} stroke="#047857" strokeWidth="3"/></svg> : <p className="mt-3 text-sm text-slate-500">No occupancy history is available for this period.</p>}
      <p className="text-xs text-slate-500">Monthly snapshots are actual values from allocation history.</p>
    </section>
    <DataTable title="Property-wise occupancy" headers={['Property', 'Occupied', 'Available', 'Capacity', 'Occupancy']} rows={report.buildings.map(item => <tr key={item.building_id}><td className="px-4 py-3">{item.building_name}</td><td className="px-4 py-3">{item.occupied_beds}</td><td className="px-4 py-3">{item.available_beds}</td><td className="px-4 py-3">{item.total_bed_capacity}</td><td className="px-4 py-3">{item.occupancy_percentage}%</td></tr>)} empty="No properties are available for this filter."/>
  </>
}

function ResidentReportView({ report }) {
  return <>
    <section className="grid gap-3 sm:grid-cols-3"><Metric label="Registered residents" value={report.summary.registered_residents}/><Metric label="Active residents" value={report.summary.active_residents}/><Metric label="Allocation records" value={report.summary.allocation_records}/></section>
    <DataTable title="Residents" headers={['Name', 'Employee ID', 'Department', 'Status', 'Registered']} rows={report.residents.map(item => <tr key={item.id}><td className="px-4 py-3">{item.full_name}</td><td className="px-4 py-3">{item.employee_id}</td><td className="px-4 py-3">{item.department}</td><td className="px-4 py-3">{item.status}</td><td className="px-4 py-3">{displayDate(item.registered_at)}</td></tr>)} empty="No resident profiles match the selected filters."/>
    <DataTable title="Allocation history and check-in / check-out" headers={['Resident', 'Property', 'Check-in', 'Expected checkout', 'Actual checkout', 'Status']} rows={report.allocations.map(item => <tr key={item.allocation_id}><td className="px-4 py-3">{item.resident_name}</td><td className="px-4 py-3">{item.building_name}</td><td className="px-4 py-3">{displayDate(item.check_in_date)}</td><td className="px-4 py-3">{displayDate(item.expected_check_out_date)}</td><td className="px-4 py-3">{displayDate(item.actual_check_out_date)}</td><td className="px-4 py-3">{item.status}</td></tr>)} empty="No allocation history matches the selected filters."/>
  </>
}

function FinancialReportView({ report }) {
  return <>
    <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><Metric label="Rent collected" value={money(report.summary.rent_collected)}/><Metric label="Outstanding" value={money(report.summary.outstanding_amount)}/><Metric label="Overdue" value={money(report.summary.overdue_amount)}/><Metric label="Payment records" value={report.summary.payment_count}/></section>
    <DataTable title="Monthly rent collected" headers={['Month', 'Completed rent payments']} rows={report.monthly_rent_collections.map(item => <tr key={item.month}><td className="px-4 py-3">{item.month}</td><td className="px-4 py-3">{money(item.amount)}</td></tr>)} empty="No completed rent payments were recorded for this period."/>
    <DataTable title="Property-wise revenue" headers={['Property', 'Revenue']} rows={report.property_revenue.map(item => <tr key={item.building_id}><td className="px-4 py-3">{item.building_name}</td><td className="px-4 py-3">{money(item.revenue)}</td></tr>)} empty="No completed revenue was recorded for this period."/>
    <DataTable title="Charges and outstanding balances" headers={['Resident', 'Description', 'Type', 'Due date', 'Status', 'Outstanding']} rows={report.charges.map(item => <tr key={item.id}><td className="px-4 py-3">{item.resident_name}</td><td className="px-4 py-3">{item.description}</td><td className="px-4 py-3">{item.charge_type}</td><td className="px-4 py-3">{displayDate(item.due_date)}</td><td className="px-4 py-3">{item.status}</td><td className="px-4 py-3">{money(item.outstanding_amount)}</td></tr>)} empty="No charges match the selected filters."/>
    <DataTable title="Payment history" headers={['Resident', 'Payment date', 'Method', 'Status', 'Amount']} rows={report.payments.map(item => <tr key={item.id}><td className="px-4 py-3">{item.resident_name}</td><td className="px-4 py-3">{displayDate(item.payment_date)}</td><td className="px-4 py-3">{item.payment_method}</td><td className="px-4 py-3">{item.status}</td><td className="px-4 py-3">{money(item.amount)}</td></tr>)} empty="No payments match the selected filters."/>
  </>
}

function MaintenanceReportView({ report }) {
  return <>
    <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><Metric label="Total requests" value={report.summary.total_requests}/><Metric label="Pending" value={report.summary.pending}/><Metric label="In progress" value={report.summary.in_progress}/><Metric label="Completed" value={report.summary.completed}/></section>
    <div className="grid gap-5 lg:grid-cols-2">
      <DataTable title="Requests by property" headers={['Property', 'Requests']} rows={report.by_building.map(item => <tr key={item.building_id}><td className="px-4 py-3">{item.building_name}</td><td className="px-4 py-3">{item.request_count}</td></tr>)} empty="No requests match the selected filters."/>
      <DataTable title="Requests by category" headers={['Category', 'Requests']} rows={report.by_category.map(item => <tr key={item.category}><td className="px-4 py-3">{item.category}</td><td className="px-4 py-3">{item.request_count}</td></tr>)} empty="No categories to display."/>
    </div>
    <DataTable title="Maintenance requests" headers={['Request', 'Property', 'Category', 'Reported', 'Status']} rows={report.requests.map(item => <tr key={item.id}><td className="px-4 py-3">{item.title}</td><td className="px-4 py-3">{item.building_name}</td><td className="px-4 py-3">{item.category}</td><td className="px-4 py-3">{displayDate(item.reported_at)}</td><td className="px-4 py-3">{item.status}</td></tr>)} empty="No maintenance requests match the selected filters."/>
  </>
}

export default function ReportsAnalyticsPage() {
  const [reportType, setReportType] = useState('occupancy')
  const [filters, setFilters] = useState({ ...defaultFilters, building_id: '', resident_status: '', allocation_status: '', charge_status: '', payment_status: '', maintenance_status: '' })
  const [applied, setApplied] = useState(defaultFilters)
  const [buildings, setBuildings] = useState([])
  const [report, setReport] = useState(null)
  const [loading, setLoading] = useState(true)
  const [exporting, setExporting] = useState(false)
  const [error, setError] = useState('')
  const params = useMemo(() => Object.fromEntries(Object.entries(applied).filter(([, value]) => value !== '')), [applied])

  useEffect(() => {
    apiClient.get('/billing/buildings')
      .then(({ data }) => setBuildings(data))
      .catch(reason => setError(errorText(reason)))
  }, [])

  useEffect(() => {
    let active = true
    apiClient.get(`/reports/${reportType}`, { params })
      .then(({ data }) => { if (active) setReport(data) })
      .catch(reason => { if (active) { setReport(null); setError(errorText(reason)) } })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [reportType, params])

  function applyFilters(event) {
    event.preventDefault()
    setLoading(true)
    setError('')
    setApplied({ ...filters })
  }

  function selectReport(type) {
    setLoading(true)
    setError('')
    setReport(null)
    setReportType(type)
  }

  async function exportExcel() {
    setExporting(true)
    setError('')
    try {
      const { data } = await apiClient.get(`/reports/${reportType}/export.xlsx`, { params, responseType: 'blob' })
      const url = URL.createObjectURL(data)
      const link = document.createElement('a')
      link.href = url
      link.download = `${reportType}-report.xlsx`
      link.click()
      URL.revokeObjectURL(url)
    } catch (reason) {
      let message = errorText(reason)
      if (reason.response?.data instanceof Blob) {
        try {
          const payload = JSON.parse(await reason.response.data.text())
          message = payload.detail || message
        } catch {
          message = errorText(reason)
        }
      }
      setError(message)
    } finally {
      setExporting(false)
    }
  }

  const statusFilter = reportType === 'residents'
    ? <><label className="space-y-1 text-sm">Resident status<select aria-label="Resident status" className={field} value={filters.resident_status} onChange={event => setFilters({ ...filters, resident_status: event.target.value })}><option value="">All statuses</option><option>Active</option><option>Inactive</option><option>On Leave</option></select></label><label className="space-y-1 text-sm">Allocation status<select aria-label="Allocation status" className={field} value={filters.allocation_status} onChange={event => setFilters({ ...filters, allocation_status: event.target.value })}><option value="">All allocation statuses</option><option>Active</option><option>Completed</option><option>Cancelled</option></select></label></>
    : reportType === 'financial'
      ? <><label className="space-y-1 text-sm">Charge status<select aria-label="Charge status" className={field} value={filters.charge_status} onChange={event => setFilters({ ...filters, charge_status: event.target.value })}><option value="">All charge statuses</option><option>Pending</option><option>Partially Paid</option><option>Paid</option><option>Overdue</option></select></label><label className="space-y-1 text-sm">Payment status<select aria-label="Payment status" className={field} value={filters.payment_status} onChange={event => setFilters({ ...filters, payment_status: event.target.value })}><option value="">All payment statuses</option><option>Pending</option><option>Completed</option><option>Failed</option></select></label></>
      : reportType === 'maintenance'
        ? <label className="space-y-1 text-sm">Maintenance status<select aria-label="Maintenance status" className={field} value={filters.maintenance_status} onChange={event => setFilters({ ...filters, maintenance_status: event.target.value })}><option value="">All statuses</option><option>Open</option><option>Assigned</option><option>In Progress</option><option>Resolved</option><option>Closed</option></select></label>
        : null

  return <div className="reports-page space-y-6">
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Management</p><h1 className="mt-2 text-3xl font-bold">Reports & analytics</h1><p className="mt-2 text-slate-600">Operational, resident, financial and maintenance reporting from recorded system data.</p></div>
      <div className="no-print flex gap-2"><button type="button" className="rounded-lg border border-emerald-800 px-4 py-2 text-sm font-semibold text-emerald-800" onClick={() => window.print()}>Export PDF</button><button type="button" className="rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50" onClick={exportExcel} disabled={exporting || loading}>{exporting ? 'Preparing Excel…' : 'Export Excel'}</button></div>
    </header>
    <nav aria-label="Report type" className="no-print flex flex-wrap gap-2">{reportOptions.map(option => <button key={option.id} type="button" aria-pressed={reportType === option.id} className={`rounded-lg border px-4 py-2 text-sm font-semibold ${reportType === option.id ? 'border-emerald-800 bg-emerald-800 text-white' : 'border-slate-300 bg-white text-slate-700'}`} onClick={() => selectReport(option.id)}>{option.label}</button>)}</nav>
    <form onSubmit={applyFilters} className="no-print grid gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-2 lg:grid-cols-4">
      <label className="space-y-1 text-sm">Start date<input aria-label="Start date" className={field} type="date" value={filters.start_date} onChange={event => setFilters({ ...filters, start_date: event.target.value })}/></label>
      <label className="space-y-1 text-sm">End date<input aria-label="End date" className={field} type="date" value={filters.end_date} onChange={event => setFilters({ ...filters, end_date: event.target.value })}/></label>
      <label className="space-y-1 text-sm">Property / building<select aria-label="Property filter" className={field} value={filters.building_id} onChange={event => setFilters({ ...filters, building_id: event.target.value })}><option value="">All accessible properties</option>{buildings.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      {statusFilter}
      <button className="rounded-lg border border-emerald-800 px-4 py-2 text-sm font-semibold text-emerald-800 sm:col-span-2 lg:col-span-4">Apply filters</button>
    </form>
    <p className="text-xs text-slate-500">Showing {params.start_date || '—'} through {params.end_date || '—'}{params.building_id ? ' · Selected property' : ' · All accessible properties'}</p>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-4 text-sm text-red-800">{error}</p>}
    {loading ? <p role="status" className="text-sm text-slate-500">Loading report…</p> : report && <div className="space-y-5">
      {reportType === 'occupancy' && <OccupancyReportView report={report}/>}
      {reportType === 'residents' && <ResidentReportView report={report}/>}
      {reportType === 'financial' && <FinancialReportView report={report}/>}
      {reportType === 'maintenance' && <MaintenanceReportView report={report}/>}
    </div>}
  </div>
}
