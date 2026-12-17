import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import apiClient from '../services/apiClient.js'
import { USER_ROLES } from '../auth/roles.js'
import { useAuth } from '../hooks/useAuth.js'
import { residentOptionLabel } from '../utils/residentOptionLabel.js'

const inputClass = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm'
const today = new Date().toISOString().slice(0, 10)
const blank = { user_id: '', building_id: '', employee_id: '', phone_number: '', department: '', designation: '', date_of_joining: '', gender: '', emergency_contact_name: '', emergency_contact_number: '', address: '' }

function apiError(error, fallback) {
  const detail = error.response?.data?.detail
  if (Array.isArray(detail)) return detail.map(item => {
    const field = item.loc?.filter(part => part !== 'body').join('.')
    return field ? `${field}: ${item.msg}` : item.msg
  }).join('; ')
  return detail || fallback
}

function StatusBadge({ status }) {
  const colors = { Active: 'bg-emerald-100 text-emerald-800', Inactive: 'bg-slate-100 text-slate-700', 'On Leave': 'bg-amber-100 text-amber-800' }
  return <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ${colors[status] || colors.Inactive}`}>{status}</span>
}

export function ResidentsPage() {
  const { user } = useAuth()
  const canManageResidents = [USER_ROLES.ADMIN, USER_ROLES.MANAGER].includes(user?.role)
  const location = useLocation()
  const navigate = useNavigate()
  const [result, setResult] = useState({ items: [], total: 0, page: 1, page_size: 10, pages: 0 })
  const [filters, setFilters] = useState({ q: '', department: '', status: '' })
  const [applied, setApplied] = useState({ q: '', department: '', status: '' })
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [success] = useState(
    location.state?.residentCreated ? 'Resident profile created successfully.' : '',
  )

  useEffect(() => {
    let current = true
    apiClient.get('/residents', { params: { ...applied, page, page_size: 10, sort_by: 'employee_id', sort_order: 'asc' } })
      .then(response => { if (current) setResult(response.data) })
      .catch(reason => { if (current) setError(apiError(reason, 'Could not load residents.')) })
      .finally(() => { if (current) setLoading(false) })
    return () => { current = false }
  }, [applied, page])

  useEffect(() => {
    if (location.state?.residentCreated) {
      navigate(location.pathname, { replace: true, state: null })
    }
  }, [location.pathname, location.state, navigate])

  function submitSearch(event) { event.preventDefault(); setLoading(true); setError(''); setPage(1); setApplied({ ...filters }) }
  return <div className="space-y-6">
    <header className="flex flex-wrap items-end justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">People</p><h1 className="mt-2 text-3xl font-bold">Resident management</h1><p className="mt-2 text-slate-600">Resident profiles and emergency contact information.</p></div>{canManageResidents && <button type="button" onClick={()=>navigate('/residents/new')} className="rounded-lg bg-emerald-800 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-emerald-900">+ Add Resident</button>}</header>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
    {success && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">{success}</p>}
    <form onSubmit={submitSearch} className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-[2fr_1fr_1fr_auto_auto]">
      <input aria-label="Search residents" className={inputClass} placeholder="Search name, employee ID or department" value={filters.q} onChange={event=>setFilters({...filters,q:event.target.value})}/>
      <input aria-label="Filter department" className={inputClass} placeholder="Department" value={filters.department} onChange={event=>setFilters({...filters,department:event.target.value})}/>
      <select aria-label="Filter status" className={inputClass} value={filters.status} onChange={event=>setFilters({...filters,status:event.target.value})}><option value="">All statuses</option><option>Active</option><option>Inactive</option><option>On Leave</option></select>
      <button className="rounded-lg border border-emerald-800 px-4 py-2 text-sm font-semibold text-emerald-800">Search</button>
      <button type="button" className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700" onClick={()=>{const empty={q:'',department:'',status:''};setFilters(empty);setApplied({...empty});setPage(1);setLoading(true);setError('')}}>Clear filters</button>
    </form>
    <section className="overflow-hidden rounded-xl border border-slate-200 bg-white">
      {loading ? <p role="status" className="p-8 text-slate-500">Loading residents…</p> : error ? <p className="p-8 text-slate-500">Resident profiles could not be loaded.</p> : result.items.length === 0 ? <div className="space-y-3 p-8 text-slate-600"><p role="status">No resident profiles found.</p>{canManageResidents && <Link to="/residents/new" className="inline-block font-semibold text-emerald-800 hover:underline">Create a profile for an existing Resident account</Link>}</div> : <>
        <div className="overflow-x-auto"><table className="w-full min-w-[680px] text-left text-sm"><thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500"><tr><th className="px-5 py-3">Resident</th><th className="px-5 py-3">Employee ID</th><th className="px-5 py-3">Department</th><th className="px-5 py-3">Phone</th><th className="px-5 py-3">Status</th></tr></thead><tbody className="divide-y divide-slate-100">{result.items.map(resident=><tr key={resident.id} className="hover:bg-slate-50"><td className="px-5 py-4"><Link className="font-semibold text-emerald-800 hover:underline" to={`/residents/${resident.id}`}>{resident.user.full_name}</Link><div className="mt-1 text-xs text-slate-500">{resident.designation}</div></td><td className="px-5 py-4">{resident.employee_id}</td><td className="px-5 py-4">{resident.department}</td><td className="px-5 py-4">{resident.phone_number}</td><td className="px-5 py-4"><StatusBadge status={resident.status}/></td></tr>)}</tbody></table></div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-5 py-4 text-sm text-slate-600"><span>{result.total} resident{result.total === 1 ? '' : 's'} · Page {result.page} of {Math.max(result.pages, 1)}</span><div className="flex gap-2"><button className="rounded border px-3 py-1.5 disabled:opacity-40" disabled={page<=1} onClick={()=>{setLoading(true);setPage(page-1)}}>Previous</button><button className="rounded border px-3 py-1.5 disabled:opacity-40" disabled={page>=result.pages} onClick={()=>{setLoading(true);setPage(page+1)}}>Next</button></div></div>
      </>}
    </section>
  </div>
}

export function ResidentFormPage() {
  const { residentId } = useParams()
  const navigate = useNavigate()
  const editing = Boolean(residentId)
  const { user } = useAuth()
  const isAdmin = user?.role === USER_ROLES.ADMIN
  const [values, setValues] = useState(blank)
  const [buildings, setBuildings] = useState([])
  const [buildingsLoading, setBuildingsLoading] = useState(!editing)
  const [eligibleUsers, setEligibleUsers] = useState([])
  const [eligibleUsersLoading, setEligibleUsersLoading] = useState(!editing && isAdmin)
  const [loading, setLoading] = useState(editing)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [assignmentMessage, setAssignmentMessage] = useState('')
  useEffect(() => {
    if (!editing) return
    apiClient.get(`/residents/${residentId}`).then(({data})=>setValues(Object.fromEntries(Object.keys(blank).filter(key=>key!=='user_id').map(key=>[key,data[key] ?? '']))))
      .catch(reason=>setError(apiError(reason,'Could not load this resident profile.'))).finally(()=>setLoading(false))
  }, [editing,residentId])
  useEffect(() => {
    if (editing) return
    let current = true
    apiClient.get('/billing/buildings')
      .then(({data})=>{if(current)setBuildings(data)})
      .catch(reason=>{if(current)setError(apiError(reason,'Could not load authorized buildings.'))})
      .finally(()=>{if(current)setBuildingsLoading(false)})
    return () => { current = false }
  }, [editing])
  useEffect(() => {
    if (editing) return
    if (!isAdmin && !values.building_id) {
      return
    }
    let current = true
    const params = isAdmin ? undefined : { building_id: Number(values.building_id) }
    apiClient.get('/residents/eligible-users', params ? { params } : undefined)
      .then(({data})=>{if(current)setEligibleUsers(data)})
      .catch(reason=>{if(current)setError(apiError(reason,'Could not load eligible Resident accounts.'))})
      .finally(()=>{if(current)setEligibleUsersLoading(false)})
    return () => { current = false }
  }, [editing, isAdmin, values.building_id])
  function change(event) {
    const { name, value } = event.target
    setValues(current=>({...current,[name]:value, ...(name === 'building_id' ? { user_id: '' } : {})}))
    if (name === 'building_id') {
      setError('')
      setEligibleUsers([])
      setEligibleUsersLoading(Boolean(value) || isAdmin)
    }
  }
  async function assignForManager() {
    setError(''); setAssignmentMessage(''); setSaving(true)
    try {
      await apiClient.post('/residents/onboarding-assignments', { user_id: Number(values.user_id), building_id: Number(values.building_id) })
      setAssignmentMessage('Account assigned to this building for Manager onboarding.')
    } catch (reason) { setError(apiError(reason,'Could not assign this account to the building.')) }
    finally { setSaving(false) }
  }
  async function submit(event) {
    event.preventDefault(); setError(''); setSaving(true)
    const payload = { ...values, date_of_joining: values.date_of_joining }
    if (!editing) payload.user_id = Number(values.user_id)
    else delete payload.user_id
    try {
      const {data} = editing ? await apiClient.put(`/residents/${residentId}`,payload) : await apiClient.post('/residents',payload)
      if (editing) navigate(`/residents/${data.id}`)
      else navigate('/residents', { state: { residentCreated: true } })
    } catch (reason) { setError(apiError(reason,'Could not save the resident profile.')) }
    finally { setSaving(false) }
  }
  const field = (name,label,type='text',required=true) => <label className="block space-y-1.5 text-sm font-medium text-slate-700" key={name}>{label}<input className={inputClass} name={name} type={type} required={required} pattern={type==='tel'?'\\+?[0-9][0-9\\s().-]{6,24}':undefined} title={type==='tel'?'Enter a valid phone number':undefined} max={type==='date'?today:undefined} value={values[name] ?? ''} onChange={change}/></label>
  if (loading) return <p className="text-slate-500">Loading resident profile…</p>
  return <div className="mx-auto max-w-3xl space-y-6"><Link to={editing?`/residents/${residentId}`:'/residents'} className="text-sm font-semibold text-emerald-800">← Back to residents</Link><header><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Resident profile</p><h1 className="mt-2 text-3xl font-bold">{editing?'Edit resident':'Add resident'}</h1></header>{error&&<p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
    {assignmentMessage&&<p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">{assignmentMessage}</p>}
    <form onSubmit={submit} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 sm:grid-cols-2">
      {!editing&&<label className="block space-y-1.5 text-sm font-medium text-slate-700">Building<select aria-label="Resident building" className={inputClass} name="building_id" required value={values.building_id} onChange={change} disabled={buildingsLoading}><option value="">{buildingsLoading?'Loading authorized buildings…':'Choose an authorized building'}</option>{buildings.map(building=><option key={building.id} value={building.id}>{building.name}</option>)}</select>{!buildingsLoading&&buildings.length===0&&<span role="status" className="block text-xs font-normal text-amber-800">No authorized buildings are available.</span>}</label>}
      {!editing&&<label className="block space-y-1.5 text-sm font-medium text-slate-700">Existing Resident account<select aria-label="Existing Resident account" className={inputClass} name="user_id" required value={values.user_id} onChange={change} disabled={eligibleUsersLoading||buildingsLoading||!values.building_id}><option value="">{eligibleUsersLoading?'Loading eligible accounts…':!values.building_id?'Select a building first':'Choose an eligible Resident account'}</option>{eligibleUsers.map(account=><option key={account.id} value={account.id}>{residentOptionLabel(account)}</option>)}</select><span className="block text-xs font-normal text-slate-500">Only eligible accounts associated with this building are shown to Managers.</span>{!eligibleUsersLoading&&values.building_id&&eligibleUsers.length===0&&<span role="status" className="block text-xs font-normal text-amber-800">No eligible Resident accounts are assigned to this building.</span>}</label>}
      {field('employee_id','Employee ID')}{field('phone_number','Phone number','tel')}{field('department','Department')}{field('designation','Designation')}{field('date_of_joining','Date of joining','date')}{field('gender','Gender')}{field('emergency_contact_name','Emergency contact name')}{field('emergency_contact_number','Emergency contact number','tel')}
      <label className="block space-y-1.5 text-sm font-medium text-slate-700 sm:col-span-2">Address<textarea className={inputClass} name="address" rows="3" required maxLength="500" value={values.address} onChange={change}/></label>
      <div className="flex flex-wrap gap-3 sm:col-span-2"><button disabled={saving||(!editing&&(buildingsLoading||eligibleUsersLoading||!values.building_id||!values.user_id))} className="rounded-lg bg-emerald-800 px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-60">{saving?'Saving…':editing?'Save changes':'Create resident'}</button>{!editing&&isAdmin&&<button type="button" disabled={saving||buildingsLoading||eligibleUsersLoading||!values.building_id||!values.user_id} onClick={assignForManager} className="rounded-lg border border-emerald-800 px-5 py-2.5 text-sm font-semibold text-emerald-900 disabled:opacity-60">Assign for Manager onboarding</button>}<Link to={editing?`/residents/${residentId}`:'/residents'} className="rounded-lg border px-5 py-2.5 text-sm font-semibold">Cancel</Link></div>
    </form>
  </div>
}

export function ResidentDetailsPage() {
  const { residentId } = useParams()
  const { user } = useAuth()
  const [resident,setResident] = useState(null)
  const [loading,setLoading] = useState(true)
  const [error,setError] = useState('')
  const [nextStatus,setNextStatus] = useState('')
  const [saving,setSaving] = useState(false)
  const canEdit = [USER_ROLES.ADMIN,USER_ROLES.MANAGER].includes(user?.role)
  const load = useCallback(()=>apiClient.get(`/residents/${residentId}`).then(response=>{setResident(response.data);setNextStatus(response.data.status)}).catch(reason=>setError(apiError(reason,'Could not load this resident profile.'))).finally(()=>setLoading(false)),[residentId])
  useEffect(()=>{load()},[load])
  async function updateStatus(event){event.preventDefault();setSaving(true);setError('');try{const {data}=await apiClient.patch(`/residents/${residentId}/status`,{status:nextStatus});setResident(data)}catch(reason){setError(apiError(reason,'Could not update resident status.'))}finally{setSaving(false)}}
  if(loading)return <p className="text-slate-500">Loading resident profile…</p>
  if(error&&!resident)return <div className="space-y-4"><p role="alert" className="rounded-lg bg-red-50 p-3 text-red-800">{error}</p><Link to="/residents" className="text-emerald-800">Back to residents</Link></div>
  if(!resident)return null
  const rows=[['Employee ID',resident.employee_id],['Department',resident.department],['Designation',resident.designation],['Phone',resident.phone_number],['Date of joining',resident.date_of_joining],['Gender',resident.gender],['Emergency contact',resident.emergency_contact_name],['Emergency number',resident.emergency_contact_number],['Address',resident.address]]
  return <div className="mx-auto max-w-4xl space-y-6"><Link to="/residents" className="text-sm font-semibold text-emerald-800">← Residents</Link>{error&&<p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}<section className="overflow-hidden rounded-xl border border-slate-200 bg-white"><header className="flex flex-wrap items-start justify-between gap-4 border-b bg-slate-50 p-6"><div><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Resident profile</p><h1 className="mt-2 text-3xl font-bold">{resident.user.full_name}</h1><p className="mt-1 text-slate-500">Resident account #{resident.user_id}</p></div><StatusBadge status={resident.status}/></header><dl className="grid gap-x-8 gap-y-5 p-6 sm:grid-cols-2">{rows.map(([label,value])=><div key={label}><dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</dt><dd className="mt-1 text-sm text-slate-800">{value}</dd></div>)}</dl><footer className="flex flex-wrap gap-3 border-t p-5">{canEdit&&<Link to={`/residents/${resident.id}/edit`} className="rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white">Edit profile</Link>}{canEdit&&<form onSubmit={updateStatus} className="flex flex-wrap gap-2"><select aria-label="Resident status" className={`${inputClass} w-auto`} value={nextStatus} onChange={event=>setNextStatus(event.target.value)}><option>Active</option><option>Inactive</option><option>On Leave</option></select><button disabled={saving} className="rounded-lg border px-4 py-2 text-sm font-semibold">Update status</button></form>}</footer></section></div>
}
