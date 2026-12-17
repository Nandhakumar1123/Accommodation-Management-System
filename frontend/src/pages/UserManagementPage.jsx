import { useCallback, useEffect, useState } from 'react'
import apiClient from '../services/apiClient.js'
import { USER_ROLES } from '../auth/roles.js'
import { residentOptionLabel } from '../utils/residentOptionLabel.js'

const field = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm'
const emptyForm = { full_name: '', email: '', mobile_number: '', password: '', role: USER_ROLES.RESIDENT }
function errorText(error) {
  const detail = error.response?.data?.detail
  return Array.isArray(detail) ? detail.map(item => item.msg).join(', ') : detail || 'Could not complete the request.'
}

export default function UserManagementPage() {
  const [users, setUsers] = useState({ items: [], total: 0, pages: 0 })
  const [buildings, setBuildings] = useState([])
  const [eligibleResidents, setEligibleResidents] = useState([])
  const [managerAssignments, setManagerAssignments] = useState([])
  const [managers, setManagers] = useState([])
  const [form, setForm] = useState(emptyForm)
  const [filters, setFilters] = useState({ q: '', role: '', is_active: '' })
  const [managerAssignment, setManagerAssignment] = useState({ manager_id: '', building_id: '' })
  const [residentAssignment, setResidentAssignment] = useState({ user_id: '', building_id: '' })
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const loadUsers = useCallback(async () => {
    setLoading(true)
    try {
      const { data } = await apiClient.get('/users', { params: { q: filters.q || undefined, role: filters.role || undefined, is_active: filters.is_active === '' ? undefined : filters.is_active, page, page_size: 20 } })
      setUsers(data)
    } catch (reason) { setError(errorText(reason)) } finally { setLoading(false) }
  }, [filters, page])

  const loadAssignments = useCallback(async () => {
    try {
      const [buildingsResponse, assignmentsResponse, managersResponse, residentsResponse] = await Promise.all([
        apiClient.get('/properties/buildings'), apiClient.get('/billing/manager-assignments'), apiClient.get('/billing/managers'), apiClient.get('/residents/eligible-users'),
      ])
      setBuildings(buildingsResponse.data)
      setManagerAssignments(assignmentsResponse.data)
      setManagers(managersResponse.data)
      setEligibleResidents(residentsResponse.data)
    } catch (reason) { setError(errorText(reason)) }
  }, [])

  useEffect(() => { loadUsers() }, [loadUsers])
  useEffect(() => { loadAssignments() }, [loadAssignments])

  async function createUser(event) {
    event.preventDefault(); setSaving(true); setError(''); setMessage('')
    try {
      await apiClient.post('/users', form)
      setForm(emptyForm); setMessage('Account created. Share the initial password securely with the user.')
      setPage(1); await loadUsers(); await loadAssignments()
    } catch (reason) { setError(errorText(reason)) } finally { setSaving(false) }
  }

  async function setActive(user, is_active) {
    setError(''); setMessage('')
    try {
      await apiClient.patch(`/users/${user.id}/active`, { is_active })
      setMessage(`${user.full_name}'s account is now ${is_active ? 'active' : 'inactive'}.`)
      await loadUsers()
    } catch (reason) { setError(errorText(reason)) }
  }

  async function assignManager(event) {
    event.preventDefault(); setError(''); setMessage('')
    try {
      await apiClient.post('/billing/manager-assignments', { manager_id: Number(managerAssignment.manager_id), building_id: Number(managerAssignment.building_id) })
      setMessage('Manager assigned to building.'); setManagerAssignment({ manager_id: '', building_id: '' }); await loadAssignments()
    } catch (reason) { setError(errorText(reason)) }
  }

  async function assignResident(event) {
    event.preventDefault(); setError(''); setMessage('')
    try {
      await apiClient.post('/residents/onboarding-assignments', { user_id: Number(residentAssignment.user_id), building_id: Number(residentAssignment.building_id) })
      setMessage('Resident account assigned to building for onboarding.'); setResidentAssignment({ user_id: '', building_id: '' }); await loadAssignments()
    } catch (reason) { setError(errorText(reason)) }
  }

  return <div className="space-y-6">
    <header><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Administration</p><h1 className="mt-2 text-3xl font-bold">User management</h1><p className="mt-2 text-slate-600">Create Resident and Accommodation Manager accounts, control account status, and assign building access. Roles cannot be changed after account creation.</p></header>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
    {message && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">{message}</p>}
    <form onSubmit={createUser} className="grid gap-4 rounded-xl border bg-white p-5 sm:grid-cols-2">
      <h2 className="text-xl font-bold sm:col-span-2">Create account</h2>
      <label className="space-y-1 text-sm font-semibold">Full name<input required maxLength="200" className={field} value={form.full_name} onChange={event => setForm({ ...form, full_name: event.target.value })}/></label>
      <label className="space-y-1 text-sm font-semibold">Email<input required type="email" className={field} value={form.email} onChange={event => setForm({ ...form, email: event.target.value })}/></label>
      <label className="space-y-1 text-sm font-semibold">Mobile number<input required type="tel" minLength="7" maxLength="30" className={field} value={form.mobile_number} onChange={event => setForm({ ...form, mobile_number: event.target.value })}/></label>
      <label className="space-y-1 text-sm font-semibold">Initial password<input required type="password" minLength="12" maxLength="128" autoComplete="new-password" className={field} value={form.password} onChange={event => setForm({ ...form, password: event.target.value })}/><span className="block text-xs font-normal text-slate-500">At least 12 characters. Passwords are never shown in account listings.</span></label>
      <label className="space-y-1 text-sm font-semibold">Role<select className={field} value={form.role} onChange={event => setForm({ ...form, role: event.target.value })}><option value={USER_ROLES.RESIDENT}>Resident</option><option value={USER_ROLES.MANAGER}>Accommodation Manager</option></select></label>
      <button disabled={saving} className="justify-self-start rounded-lg bg-emerald-800 px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50">{saving ? 'Creating…' : 'Create account'}</button>
    </form>
    <div className="grid gap-5 lg:grid-cols-2">
      <form onSubmit={assignManager} className="grid gap-3 rounded-xl border bg-white p-5"><h2 className="font-bold">Assign Manager to building</h2><label className="space-y-1 text-sm">Manager<select required className={field} value={managerAssignment.manager_id} onChange={event => setManagerAssignment({ ...managerAssignment, manager_id: event.target.value })}><option value="">Choose Manager</option>{managers.map(item => <option key={item.id} value={item.id}>{item.full_name}</option>)}</select></label><label className="space-y-1 text-sm">Building<select required className={field} value={managerAssignment.building_id} onChange={event => setManagerAssignment({ ...managerAssignment, building_id: event.target.value })}><option value="">Choose building</option>{buildings.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><button className="justify-self-start rounded border px-4 py-2 text-sm font-semibold">Assign building</button><p className="text-xs text-slate-500">Current assignments: {managerAssignments.length}</p></form>
      <form onSubmit={assignResident} className="grid gap-3 rounded-xl border bg-white p-5"><h2 className="font-bold">Assign Resident account for onboarding</h2><label className="space-y-1 text-sm">Eligible account<select required className={field} value={residentAssignment.user_id} onChange={event => setResidentAssignment({ ...residentAssignment, user_id: event.target.value })}><option value="">Choose Resident account</option>{eligibleResidents.map(item => <option key={item.id} value={item.id}>{residentOptionLabel(item)}</option>)}</select></label><label className="space-y-1 text-sm">Building<select required className={field} value={residentAssignment.building_id} onChange={event => setResidentAssignment({ ...residentAssignment, building_id: event.target.value })}><option value="">Choose building</option>{buildings.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><button className="justify-self-start rounded border px-4 py-2 text-sm font-semibold">Assign for onboarding</button></form>
    </div>
    <section className="space-y-4 rounded-xl border bg-white p-5"><h2 className="text-xl font-bold">Accounts</h2><form className="grid gap-3 sm:grid-cols-4" onSubmit={event => { event.preventDefault(); setPage(1); loadUsers() }}><input aria-label="Search accounts" placeholder="Name, email or mobile" className={field} value={filters.q} onChange={event => setFilters({ ...filters, q: event.target.value })}/><select aria-label="Filter role" className={field} value={filters.role} onChange={event => { setPage(1); setFilters({ ...filters, role: event.target.value }) }}><option value="">All roles</option>{Object.values(USER_ROLES).map(role => <option key={role}>{role}</option>)}</select><select aria-label="Filter account status" className={field} value={filters.is_active} onChange={event => { setPage(1); setFilters({ ...filters, is_active: event.target.value }) }}><option value="">All account states</option><option value="true">Active</option><option value="false">Inactive</option></select><button className="rounded border px-4 py-2 text-sm font-semibold">Search</button></form>
      {loading ? <p role="status">Loading accounts…</p> : users.items.length === 0 ? <p>No accounts match these filters.</p> : <div className="overflow-x-auto"><table className="w-full min-w-[680px] text-left text-sm"><thead className="bg-slate-50 text-xs uppercase"><tr><th className="p-3">User</th><th className="p-3">Mobile</th><th className="p-3">Role</th><th className="p-3">Status</th><th className="p-3">Action</th></tr></thead><tbody className="divide-y">{users.items.map(item => <tr key={item.id}><td className="p-3"><span className="font-semibold">{item.full_name}</span><span className="block text-xs text-slate-500">{item.email}</span></td><td className="p-3">{item.mobile_number || '—'}</td><td className="p-3">{item.role}</td><td className="p-3">{item.is_active ? 'Active' : 'Inactive'}</td><td className="p-3"><button type="button" onClick={() => setActive(item, !item.is_active)} className="rounded border px-3 py-1.5 text-xs font-semibold">{item.is_active ? 'Deactivate' : 'Activate'}</button></td></tr>)}</tbody></table></div>}
      <footer className="flex items-center justify-between text-sm text-slate-600"><span>{users.total} accounts · Page {page} of {Math.max(users.pages, 1)}</span><div className="flex gap-2"><button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)} className="rounded border px-3 py-1 disabled:opacity-40">Previous</button><button type="button" disabled={page >= users.pages} onClick={() => setPage(page + 1)} className="rounded border px-3 py-1 disabled:opacity-40">Next</button></div></footer>
    </section>
  </div>
}
