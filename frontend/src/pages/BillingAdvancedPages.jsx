import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import apiClient from '../services/apiClient.js'
import { USER_ROLES } from '../auth/roles.js'
import { useAuth } from '../hooks/useAuth.js'
import { residentOptionLabel } from '../utils/residentOptionLabel.js'

const field = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm'
const money = value => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(Number(value || 0))
const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const errorText = (error, fallback) => {
  const detail = error.response?.data?.detail
  return Array.isArray(detail) ? detail.map(item => item.msg).join(', ') : detail || fallback
}
const staffRoles = [USER_ROLES.ADMIN, USER_ROLES.MANAGER]

function Field({ label, children }) {
  return <label className="space-y-1 text-sm font-medium">{label}{children}</label>
}

function Statement({ data, onPrint }) {
  if (!data) return <p className="text-slate-500">No statement data is available.</p>
  return <div className="space-y-5">
    <header className="flex flex-wrap items-end justify-between gap-3">
      <div><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Resident statement</p><h1 className="mt-2 text-3xl font-bold">{data.resident_name}</h1><p className="text-slate-600">Employee ID {data.employee_id}</p></div>
      <button type="button" onClick={onPrint} className="rounded-lg border border-emerald-800 px-4 py-2 text-sm font-semibold text-emerald-800 print:hidden">Print statement</button>
    </header>
    <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Metric title="Billed" value={money(data.total_billed)}/>
      <Metric title="Completed payments" value={money(data.total_completed_payments)}/>
      <Metric title="Outstanding balance" value={money(data.outstanding_balance)}/>
      <Metric title="Overdue" value={money(data.overdue_amount)} warning/>
    </section>
    <DataTable title="Charges" empty="No charges in this billing period." headers={['Description', 'Period', 'Due date', 'Status', 'Amount', 'Outstanding']}>
      {data.charges.items.map(item => <tr key={item.id}><td className="px-4 py-3">{item.description}</td><td className="px-4 py-3">{months[item.billing_month - 1]} {item.billing_year}</td><td className="px-4 py-3">{item.due_date || '—'}</td><td className="px-4 py-3">{item.status}</td><td className="px-4 py-3 text-right">{money(item.amount)}</td><td className="px-4 py-3 text-right">{money(item.outstanding_amount)}</td></tr>)}
    </DataTable>
    <DataTable title="Payment history" empty="No payments in this billing period." headers={['Date', 'Method', 'Reference', 'Status', 'Amount']}>
      {data.payments.items.map(item => <tr key={item.id}><td className="px-4 py-3">{item.payment_date}</td><td className="px-4 py-3">{item.payment_method}</td><td className="px-4 py-3">{item.reference_number || '—'}</td><td className="px-4 py-3">{item.status}</td><td className="px-4 py-3 text-right">{money(item.amount)}</td></tr>)}
    </DataTable>
  </div>
}

function Metric({ title, value, warning = false }) {
  return <article className={`rounded-xl border p-4 ${warning ? 'border-amber-200 bg-amber-50' : 'bg-white'}`}><p className="text-sm text-slate-500">{title}</p><p className="mt-2 text-2xl font-bold">{value}</p></article>
}

function DataTable({ title, empty, headers, children }) {
  const hasRows = Array.isArray(children) ? children.length > 0 : Boolean(children)
  return <section className="overflow-hidden rounded-xl border bg-white">
    <header className="border-b bg-slate-50 px-5 py-4"><h2 className="font-bold">{title}</h2></header>
    {!hasRows ? <p className="p-5 text-sm text-slate-500">{empty}</p> : <div className="overflow-x-auto"><table className="w-full min-w-[620px] text-left text-sm"><thead className="text-xs uppercase text-slate-500"><tr>{headers.map(header => <th className="px-4 py-3" key={header}>{header}</th>)}</tr></thead><tbody className="divide-y">{children}</tbody></table></div>}
  </section>
}

function ResidentStatementPage({ own = false }) {
  const { residentId } = useParams()
  const [period, setPeriod] = useState({ month: '', year: '' })
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    if (Boolean(period.month) !== Boolean(period.year)) {
      setLoading(false)
      setData(null)
      return () => { active = false }
    }
    setLoading(true)
    setError('')
    const url = own ? '/billing/my-statement' : `/billing/residents/${residentId}/statement`
    apiClient.get(url, { params: { billing_month: period.month || undefined, billing_year: period.year || undefined } })
      .then(({ data: statement }) => { if (active) setData(statement) })
      .catch(reason => { if (active) setError(errorText(reason, 'Could not load this statement.')) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [own, residentId, period.month, period.year])
  const invalidPeriod = Boolean(period.month) !== Boolean(period.year)
  return <div className="space-y-6">
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div><label className="mr-3 text-sm font-semibold">Month<select aria-label="Statement month" className={`${field} mt-1 min-w-40`} value={period.month} onChange={event => setPeriod({ ...period, month: event.target.value })}><option value="">All months</option>{months.map((month, index) => <option key={month} value={index + 1}>{month}</option>)}</select></label><label className="text-sm font-semibold">Year<input aria-label="Statement year" className={`${field} mt-1 w-36`} type="number" min="2000" max="9999" value={period.year} onChange={event => setPeriod({ ...period, year: event.target.value })} placeholder="All years"/></label></div>
      {!own && <Link className="text-sm font-semibold text-emerald-800" to="/billing">← Billing dashboard</Link>}
    </div>
    {invalidPeriod && <p role="alert" className="text-sm text-rose-700">Choose both a month and year, or clear both filters.</p>}
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
    {loading ? <p role="status" className="text-slate-500">Loading statement…</p> : <div className="print:space-y-4"><Statement data={data} onPrint={() => window.print()}/></div>}
  </div>
}

export function ResidentBillingPage() {
  return <ResidentStatementPage own/>
}

export function BillingDashboardPage() {
  const { user } = useAuth()
  if (user?.role === USER_ROLES.RESIDENT) return <ResidentBillingPage/>
  return <StaffBillingDashboard/>
}

function StaffBillingDashboard() {
  const { user } = useAuth()
  const today = new Date()
  const [filters, setFilters] = useState({ month: String(today.getMonth() + 1), year: String(today.getFullYear()), building_id: '' })
  const [data, setData] = useState(null)
  const [buildings, setBuildings] = useState([])
  const [charges, setCharges] = useState([])
  const [payments, setPayments] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [generating, setGenerating] = useState(false)
  async function load() {
    setLoading(true); setError('')
    const params = { billing_month: filters.month || undefined, billing_year: filters.month ? filters.year || undefined : undefined, building_id: filters.building_id || undefined }
    try {
      const [summary, chargePage, paymentPage] = await Promise.all([
        apiClient.get('/billing/summary', { params }),
        apiClient.get('/billing/charges', { params: { ...params, page: 1, page_size: 8 } }),
        apiClient.get('/billing/payments', { params: { building_id: params.building_id, payment_month: params.billing_month, payment_year: params.billing_month ? params.billing_year : undefined, page: 1, page_size: 8 } }),
      ])
      setData(summary.data); setCharges(chargePage.data.items); setPayments(paymentPage.data.items)
    } catch (reason) { setError(errorText(reason, 'Could not load billing data.')) }
    finally { setLoading(false) }
  }
  useEffect(() => {
    let active = true
    apiClient.get('/billing/buildings').then(({ data: result }) => { if (active) setBuildings(result) }).catch(reason => { if (active) setError(errorText(reason, 'Could not load buildings.')) })
    return () => { active = false }
  }, [])
  useEffect(() => { load() }, [filters.month, filters.year, filters.building_id])
  async function generate(event) {
    event.preventDefault()
    if (!window.confirm(`Generate rent charges for ${months[Number(filters.month) - 1]} ${filters.year}?`)) return
    setGenerating(true); setNotice(''); setError('')
    try {
      const { data: result } = await apiClient.post('/billing/charges/generate-rent', {
        billing_month: Number(filters.month), billing_year: Number(filters.year),
        building_id: filters.building_id ? Number(filters.building_id) : null,
      })
      setNotice(`Rent generation complete: ${result.created_count} created, ${result.skipped_count} already existed, ${result.failed_count} failed.`)
      await load()
    } catch (reason) { setError(errorText(reason, 'Could not generate rent charges.')) }
    finally { setGenerating(false) }
  }
  return <div className="space-y-6">
    <header className="flex flex-wrap items-end justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Finance</p><h1 className="mt-2 text-3xl font-bold">Billing dashboard</h1><p className="mt-2 text-slate-600">Period summary, collections, outstanding balances, and rent generation.</p></div><div className="flex flex-wrap gap-2"><Link className="rounded-lg border border-emerald-800 px-4 py-2 text-sm font-semibold text-emerald-800" to="/billing/charges">Manage charges</Link><Link className="rounded-lg border border-emerald-800 px-4 py-2 text-sm font-semibold text-emerald-800" to="/billing/residents">Resident statements</Link><Link className="rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white" to="/billing/payments/new">Record payment</Link>{user?.role === USER_ROLES.ADMIN && <Link className="rounded-lg border px-4 py-2 text-sm font-semibold" to="/billing/rent-configurations">Rent rates</Link>}</div></header>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
    {notice && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">{notice}</p>}
    <form className="grid gap-3 rounded-xl border bg-white p-4 sm:grid-cols-3">
      <select aria-label="Building filter" className={field} value={filters.building_id} onChange={event => setFilters({ ...filters, building_id: event.target.value })}><option value="">All buildings</option>{buildings.map(building => <option key={building.id} value={building.id}>{building.name}</option>)}</select>
      <select aria-label="Billing month" className={field} value={filters.month} onChange={event => setFilters({ ...filters, month: event.target.value })}><option value="">All months</option>{months.map((month, index) => <option key={month} value={index + 1}>{month}</option>)}</select>
      <input aria-label="Billing year" className={field} type="number" min="2000" max="9999" value={filters.year} onChange={event => setFilters({ ...filters, year: event.target.value })}/>
    </form>
    {staffRoles.includes(user?.role) && <form onSubmit={generate} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4"><p className="text-sm text-emerald-950">Generate monthly rent charges for the selected period. Re-running is safe and skips existing rent charges.</p><button disabled={generating || !filters.month || !filters.year} className="rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{generating ? 'Generating…' : 'Generate rent charges'}</button></form>}
    {loading ? <p role="status" className="text-slate-500">Loading billing data…</p> : data && <>
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5"><Metric title="Total billed" value={money(data.total_billed)}/><Metric title="Collected" value={money(data.total_completed_payments)}/><Metric title="Outstanding" value={money(data.outstanding_balance)}/><Metric title="Overdue" value={money(data.overdue_amount)} warning/><Metric title="Residents with balance" value={data.residents_with_balance}/></section>
      <div className="rounded-xl border bg-white p-4"><h2 className="font-bold">Monthly billing summary</h2><p className="mt-1 text-sm text-slate-600">{filters.month ? `${months[Number(filters.month) - 1]} ${filters.year}` : 'All billing periods'}{filters.building_id ? ' · Selected building' : ' · All buildings'}</p><p className="mt-2 text-sm">Charges and completed payments for the selected billing period are shown below.</p></div>
      <DataTable title="Recent charges" empty="No charges match this period." headers={['Resident', 'Description', 'Period', 'Status', 'Amount']}>{charges.map(charge => <tr key={charge.id}><td className="px-4 py-3"><Link className="font-semibold text-emerald-800" to={`/billing/residents/${charge.resident_id}`}>{charge.resident_name}</Link></td><td className="px-4 py-3">{charge.description}</td><td className="px-4 py-3">{months[charge.billing_month - 1]} {charge.billing_year}</td><td className="px-4 py-3">{charge.status}</td><td className="px-4 py-3 text-right">{money(charge.amount)}</td></tr>)}</DataTable>
      <DataTable title="Recent payments" empty="No payments match this period." headers={['Resident', 'Date', 'Method', 'Status', 'Amount']}>{payments.map(payment => <tr key={payment.id}><td className="px-4 py-3"><Link className="font-semibold text-emerald-800" to={`/billing/residents/${payment.resident_id}`}>{payment.resident_name}</Link></td><td className="px-4 py-3">{payment.payment_date}</td><td className="px-4 py-3">{payment.payment_method}</td><td className="px-4 py-3">{payment.status}</td><td className="px-4 py-3 text-right">{money(payment.amount)}</td></tr>)}</DataTable>
    </>}
  </div>
}

export function ChargesManagementPage() {
  const [filters, setFilters] = useState({ resident_id: '', building_id: '', billing_month: '', billing_year: '', charge_type: '', status: '' })
  const [residents, setResidents] = useState([])
  const [buildings, setBuildings] = useState([])
  const [result, setResult] = useState({ items: [], total: 0 })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  useEffect(() => {
    Promise.all([apiClient.get('/billing/eligible-residents', { params: { page: 1, page_size: 100 } }), apiClient.get('/billing/buildings')])
      .then(([residentResponse, buildingResponse]) => { setResidents(residentResponse.data.items); setBuildings(buildingResponse.data) })
      .catch(reason => setError(errorText(reason, 'Could not load filters.')))
  }, [])
  useEffect(() => {
    let active = true
    const hasMonth = Boolean(filters.billing_month)
    const hasYear = Boolean(filters.billing_year)
    if (hasMonth !== hasYear) {
      setLoading(false)
      setError('Choose both a billing month and year, or clear both filters.')
      return () => { active = false }
    }
    setLoading(true); setError('')
    apiClient.get('/billing/charges', { params: { ...filters, billing_month: hasMonth ? filters.billing_month : undefined, billing_year: hasMonth ? filters.billing_year : undefined, page: 1, page_size: 50 } })
      .then(({ data }) => { if (active) setResult(data) })
      .catch(reason => { if (active) setError(errorText(reason, 'Could not load charges.')) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [filters])
  function update(key, value) { setFilters(current => ({ ...current, [key]: value })) }
  return <div className="space-y-6">
    <header className="flex flex-wrap items-end justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Finance</p><h1 className="mt-2 text-3xl font-bold">Charges management</h1></div><Link className="rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white" to="/billing/charges/new">Create additional charge</Link></header>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
    <section className="grid gap-3 rounded-xl border bg-white p-4 sm:grid-cols-2 lg:grid-cols-3">
      <select aria-label="Resident filter" className={field} value={filters.resident_id} onChange={event => update('resident_id', event.target.value)}><option value="">All residents</option>{residents.map(resident => <option key={resident.id} value={resident.id}>{residentOptionLabel(resident)}</option>)}</select>
      <select aria-label="Building filter" className={field} value={filters.building_id} onChange={event => update('building_id', event.target.value)}><option value="">All buildings</option>{buildings.map(building => <option key={building.id} value={building.id}>{building.name}</option>)}</select>
      <select aria-label="Charge type filter" className={field} value={filters.charge_type} onChange={event => update('charge_type', event.target.value)}><option value="">All charge types</option>{['Rent', 'Electricity', 'Water', 'Maintenance', 'Other'].map(type => <option key={type}>{type}</option>)}</select>
      <select aria-label="Charge status filter" className={field} value={filters.status} onChange={event => update('status', event.target.value)}><option value="">All statuses</option>{['Pending', 'Partially Paid', 'Paid', 'Overdue'].map(status => <option key={status}>{status}</option>)}</select>
      <select aria-label="Billing month filter" className={field} value={filters.billing_month} onChange={event => update('billing_month', event.target.value)}><option value="">All months</option>{months.map((month, index) => <option key={month} value={index + 1}>{month}</option>)}</select>
      <input aria-label="Billing year filter" className={field} type="number" min="2000" max="9999" placeholder="All years" value={filters.billing_year} onChange={event => update('billing_year', event.target.value)}/>
    </section>
    <section className="overflow-hidden rounded-xl border bg-white">{loading ? <p role="status" className="p-6 text-slate-500">Loading charges…</p> : result.items.length === 0 ? <p className="p-6 text-slate-500">No charges match these filters.</p> : <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-left text-sm"><thead className="bg-slate-50 text-xs uppercase text-slate-500"><tr>{['Resident', 'Description', 'Period', 'Due date', 'Status', 'Billed', 'Outstanding', 'Details'].map(item => <th className="px-4 py-3" key={item}>{item}</th>)}</tr></thead><tbody className="divide-y">{result.items.map(item => <tr key={item.id}><td className="px-4 py-3">{item.resident_name}</td><td className="px-4 py-3">{item.description}</td><td className="px-4 py-3">{months[item.billing_month - 1]} {item.billing_year}</td><td className="px-4 py-3">{item.due_date || '—'}</td><td className="px-4 py-3">{item.status}</td><td className="px-4 py-3 text-right">{money(item.amount)}</td><td className="px-4 py-3 text-right">{money(item.outstanding_amount)}</td><td className="px-4 py-3"><Link className="font-semibold text-emerald-800" to={`/billing/charges/${item.id}`}>View</Link></td></tr>)}</tbody></table></div>}</section>
    <p className="text-sm text-slate-600">{result.total} charge(s)</p>
  </div>
}

export function AdditionalChargePage() {
  const [residents, setResidents] = useState([])
  const [allocations, setAllocations] = useState([])
  const [form, setForm] = useState({ resident_id: '', allocation_id: '', charge_type: 'Electricity', amount: '', description: '', billing_month: String(new Date().getMonth() + 1), billing_year: String(new Date().getFullYear()), due_date: '' })
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  useEffect(() => {
    apiClient.get('/billing/eligible-residents', { params: { page: 1, page_size: 100 } })
      .then(({ data }) => setResidents(data.items))
      .catch(reason => setError(errorText(reason, 'Could not load residents.')))
      .finally(() => setLoading(false))
  }, [])
  useEffect(() => {
    if (!form.resident_id) { setAllocations([]); return }
    apiClient.get(`/allocations/resident/${form.resident_id}`)
      .then(({ data }) => setAllocations(data.filter(item => item.status !== 'Cancelled')))
      .catch(reason => setError(errorText(reason, 'Could not load resident allocations.')))
  }, [form.resident_id])
  async function submit(event) {
    event.preventDefault(); setError(''); setNotice('')
    if (!window.confirm(`Create this ${form.charge_type.toLowerCase()} charge for ${money(form.amount)}?`)) return
    setSaving(true)
    try {
      const { data } = await apiClient.post('/billing/charges', {
        ...form, resident_id: Number(form.resident_id), allocation_id: Number(form.allocation_id),
        billing_month: Number(form.billing_month), billing_year: Number(form.billing_year),
        due_date: form.due_date || null,
      })
      setNotice(`Charge ${data.id} created successfully.`)
      setForm(current => ({ ...current, amount: '', description: '' }))
    } catch (reason) { setError(errorText(reason, 'Could not create charge.')) }
    finally { setSaving(false) }
  }
  return <div className="mx-auto max-w-3xl space-y-6">
    <header><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Resident billing</p><h1 className="mt-2 text-3xl font-bold">Create additional charge</h1><p className="mt-2 text-slate-600">Charges are attached to a resident allocation and retained in the monthly statement.</p></header>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}{notice && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">{notice}</p>}
    {loading ? <p role="status" className="text-slate-500">Loading residents…</p> : <form onSubmit={submit} className="grid gap-4 rounded-xl border bg-white p-5 sm:grid-cols-2">
      <Field label="Resident"><select className={field} required value={form.resident_id} onChange={event => setForm({ ...form, resident_id: event.target.value, allocation_id: '' })}><option value="">Choose resident</option>{residents.map(resident => <option key={resident.id} value={resident.id}>{residentOptionLabel(resident)}</option>)}</select></Field>
      <Field label="Allocation"><select className={field} required disabled={!form.resident_id} value={form.allocation_id} onChange={event => setForm({ ...form, allocation_id: event.target.value })}><option value="">Choose allocation</option>{allocations.map(allocation => <option key={allocation.id} value={allocation.id}>#{allocation.id} · {allocation.building_name} / {allocation.room_number} · {allocation.check_in_date}</option>)}</select></Field>
      <Field label="Charge type"><select className={field} value={form.charge_type} onChange={event => setForm({ ...form, charge_type: event.target.value })}>{['Electricity', 'Water', 'Maintenance', 'Other'].map(type => <option key={type}>{type}</option>)}</select></Field>
      <Field label="Amount"><input className={field} type="number" min="0.01" step="0.01" required value={form.amount} onChange={event => setForm({ ...form, amount: event.target.value })}/></Field>
      <Field label="Billing month"><select className={field} value={form.billing_month} onChange={event => setForm({ ...form, billing_month: event.target.value })}>{months.map((month, index) => <option key={month} value={index + 1}>{month}</option>)}</select></Field>
      <Field label="Billing year"><input className={field} type="number" min="2000" max="9999" required value={form.billing_year} onChange={event => setForm({ ...form, billing_year: event.target.value })}/></Field>
      <Field label="Due date (optional)"><input className={field} type="date" value={form.due_date} onChange={event => setForm({ ...form, due_date: event.target.value })}/></Field>
      <Field label="Description"><input className={field} maxLength="2000" required value={form.description} onChange={event => setForm({ ...form, description: event.target.value })}/></Field>
      <button className="justify-self-start rounded-lg bg-emerald-800 px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50" disabled={saving || !form.resident_id || !form.allocation_id}>{saving ? 'Creating…' : 'Create charge'}</button>
    </form>}
  </div>
}

export function ChargeDetailsPage() {
  const { chargeId } = useParams()
  const [charge, setCharge] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => { apiClient.get(`/billing/charges/${chargeId}`).then(({ data }) => setCharge(data)).catch(reason => setError(errorText(reason, 'Could not load charge details.'))) }, [chargeId])
  if (error) return <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>
  if (!charge) return <p role="status" className="text-slate-500">Loading charge details…</p>
  return <div className="mx-auto max-w-3xl space-y-5"><Link className="text-sm font-semibold text-emerald-800" to="/billing/charges">← Charges</Link><header><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Charge details</p><h1 className="mt-2 text-3xl font-bold">{charge.description}</h1></header><dl className="grid gap-4 rounded-xl border bg-white p-5 sm:grid-cols-2">{[['Resident', charge.resident_name], ['Type', charge.charge_type], ['Billing period', `${months[charge.billing_month - 1]} ${charge.billing_year}`], ['Due date', charge.due_date || '—'], ['Status', charge.status], ['Amount billed', money(charge.amount)], ['Amount paid', money(charge.amount_paid)], ['Outstanding', money(charge.outstanding_amount)], ['Allocation', charge.allocation_id]].map(([label, value]) => <div key={label}><dt className="text-sm text-slate-500">{label}</dt><dd className="mt-1 font-semibold">{value}</dd></div>)}</dl><Link className="font-semibold text-emerald-800" to={`/billing/residents/${charge.resident_id}`}>View resident statement →</Link></div>
}

export function PaymentManagementPage() {
  const { user } = useAuth()
  const [residents, setResidents] = useState([])
  const [charges, setCharges] = useState([])
  const [payments, setPayments] = useState([])
  const [form, setForm] = useState({ resident_id: '', charge_id: '', amount: '', payment_date: new Date().toISOString().slice(0, 10), payment_method: 'Bank Transfer', status: 'Completed', reference_number: '', notes: '' })
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  useEffect(() => {
    apiClient.get('/billing/eligible-residents', { params: { page: 1, page_size: 100 } })
      .then(({ data }) => setResidents(data.items))
      .catch(reason => setError(errorText(reason, 'Could not load residents.')))
      .finally(() => setLoading(false))
  }, [])
  useEffect(() => {
    if (!form.resident_id) { setCharges([]); setPayments([]); return }
    Promise.all([
      apiClient.get(`/billing/residents/${form.resident_id}/charges`, { params: { page: 1, page_size: 100 } }),
      apiClient.get('/billing/payments', { params: { resident_id: form.resident_id, page: 1, page_size: 100 } }),
    ]).then(([chargeResponse, paymentResponse]) => {
      setCharges(chargeResponse.data.items.filter(charge => Number(charge.outstanding_amount) > 0))
      setPayments(paymentResponse.data.items)
    }).catch(reason => setError(errorText(reason, 'Could not load this resident’s billing history.')))
  }, [form.resident_id])
  async function submit(event) {
    event.preventDefault(); setError(''); setNotice('')
    if (form.status === 'Completed' && !window.confirm(`Record ${money(form.amount)} against the selected charge?`)) return
    setSaving(true)
    let payment
    try {
      const { data } = await apiClient.post('/billing/payments', {
        ...form, resident_id: Number(form.resident_id), charge_id: Number(form.charge_id), reference_number: form.reference_number || null, notes: form.notes || null,
      })
      payment = data
    } catch (reason) {
      setError(errorText(reason, 'Could not record payment.'))
      setSaving(false)
      return
    }
    setNotice(`Payment ${payment.id} recorded as ${payment.status}.`)
    setForm(current => ({ ...current, amount: '', reference_number: '', notes: '' }))
    try {
      const [chargeResponse, paymentResponse] = await Promise.all([
        apiClient.get(`/billing/residents/${form.resident_id}/charges`, { params: { page: 1, page_size: 100 } }),
        apiClient.get('/billing/payments', { params: { resident_id: form.resident_id, page: 1, page_size: 100 } }),
      ])
      setCharges(chargeResponse.data.items.filter(charge => Number(charge.outstanding_amount) > 0))
      setPayments(paymentResponse.data.items)
    } catch (reason) {
      setError(`Payment ${payment.id} was recorded, but billing history could not be refreshed: ${errorText(reason, 'refresh failed')}`)
    }
    finally { setSaving(false) }
  }
  if (!staffRoles.includes(user?.role)) return <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">You do not have permission to record payments.</p>
  return <div className="mx-auto max-w-4xl space-y-6">
    <header><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Payment management</p><h1 className="mt-2 text-3xl font-bold">Record payment</h1><p className="mt-2 text-slate-600">Completed payments are allocated to the selected charge and cannot be edited.</p></header>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}{notice && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">{notice}</p>}
    {loading ? <p role="status" className="text-slate-500">Loading residents…</p> : <form onSubmit={submit} className="grid gap-4 rounded-xl border bg-white p-5 sm:grid-cols-2">
      <Field label="Resident"><select className={field} required value={form.resident_id} onChange={event => setForm({ ...form, resident_id: event.target.value, charge_id: '' })}><option value="">Choose resident</option>{residents.map(resident => <option key={resident.id} value={resident.id}>{residentOptionLabel(resident)}</option>)}</select></Field>
      <Field label="Outstanding charge"><select className={field} required disabled={!form.resident_id} value={form.charge_id} onChange={event => { const selected = charges.find(charge => String(charge.id) === event.target.value); setForm({ ...form, charge_id: event.target.value, amount: selected?.outstanding_amount || '' }) }}><option value="">Choose charge</option>{charges.map(charge => <option key={charge.id} value={charge.id}>#{charge.id} · {charge.description} · balance {money(charge.outstanding_amount)}</option>)}</select></Field>
      <Field label="Amount"><input className={field} type="number" min="0.01" step="0.01" max={charges.find(charge => String(charge.id) === form.charge_id)?.outstanding_amount} required value={form.amount} onChange={event => setForm({ ...form, amount: event.target.value })}/></Field>
      <Field label="Payment date"><input className={field} type="date" required value={form.payment_date} onChange={event => setForm({ ...form, payment_date: event.target.value })}/></Field>
      <Field label="Method"><select className={field} value={form.payment_method} onChange={event => setForm({ ...form, payment_method: event.target.value })}>{['Cash', 'Bank Transfer', 'UPI', 'Other'].map(method => <option key={method}>{method}</option>)}</select></Field>
      <Field label="Status"><select className={field} value={form.status} onChange={event => setForm({ ...form, status: event.target.value })}>{['Completed', 'Pending', 'Failed'].map(status => <option key={status}>{status}</option>)}</select></Field>
      <Field label="Reference number (optional)"><input className={field} maxLength="100" value={form.reference_number} onChange={event => setForm({ ...form, reference_number: event.target.value })}/></Field>
      <Field label="Notes (optional)"><input className={field} maxLength="2000" value={form.notes} onChange={event => setForm({ ...form, notes: event.target.value })}/></Field>
      <button className="justify-self-start rounded-lg bg-emerald-800 px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50" disabled={saving || !form.charge_id}>{saving ? 'Recording…' : 'Record payment'}</button>
    </form>}
    <DataTable title="Payment history" empty="Select a resident to see payment history." headers={['Date', 'Method', 'Reference', 'Status', 'Amount', 'Allocated to']}>{payments.map(payment => <tr key={payment.id}><td className="px-4 py-3">{payment.payment_date}</td><td className="px-4 py-3">{payment.payment_method}</td><td className="px-4 py-3">{payment.reference_number || '—'}</td><td className="px-4 py-3">{payment.status}</td><td className="px-4 py-3 text-right">{money(payment.amount)}</td><td className="px-4 py-3">{payment.allocations.map(item => `#${item.charge_id} (${money(item.amount)})`).join(', ') || '—'}</td></tr>)}</DataTable>
  </div>
}

export function StaffResidentStatementPage() {
  return <ResidentStatementPage/>
}
