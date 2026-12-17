import { useEffect, useState } from 'react'
import apiClient from '../services/apiClient.js'
import { residentOptionLabel } from '../utils/residentOptionLabel.js'

const inputClass = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm'
const profileFields = [
  ['employee_id', 'Employee ID'], ['phone_number', 'Phone number'], ['department', 'Department'],
  ['designation', 'Designation'], ['gender', 'Gender'], ['emergency_contact_name', 'Emergency contact name'],
  ['emergency_contact_number', 'Emergency contact number'], ['address', 'Address'],
]
const today = new Date().toISOString().slice(0, 10)
const blankProfile = Object.fromEntries(profileFields.map(([key]) => [key, '']))
function message(error) {
  const detail = error.response?.data?.detail
  return Array.isArray(detail) ? detail.map(item => item.msg).join(', ') : detail || 'The request could not be completed.'
}

export default function NewEmployeeOnboardingPage() {
  const [buildings, setBuildings] = useState([])
  const [employees, setEmployees] = useState([])
  const [buildingId, setBuildingId] = useState('')
  const [userId, setUserId] = useState('')
  const [profile, setProfile] = useState(blankProfile)
  const [preferences, setPreferences] = useState({ preferred_room_type: '', monthly_budget: '', preferred_amenities: '' })
  const [checkIn, setCheckIn] = useState(today)
  const [checkOut, setCheckOut] = useState('')
  const [result, setResult] = useState(null)
  const [selectedBed, setSelectedBed] = useState(null)
  const [loading, setLoading] = useState(false)
  const [employeeLoading, setEmployeeLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  useEffect(() => {
    apiClient.get('/billing/buildings')
      .then(({ data }) => setBuildings(data))
      .catch(reason => setError(message(reason)))
  }, [])

  useEffect(() => {
    if (!buildingId) return
    let live = true
    apiClient.get('/residents/eligible-users', { params: { building_id: Number(buildingId) } })
      .then(({ data }) => { if (live) setEmployees(data) })
      .catch(reason => { if (live) setError(message(reason)) })
      .finally(() => { if (live) setEmployeeLoading(false) })
    return () => { live = false }
  }, [buildingId])

  function changeProfile(key, value) {
    setProfile(current => ({ ...current, [key]: value }))
    setResult(null); setSelectedBed(null); setSuccess('')
  }

  async function recommend(event) {
    event.preventDefault(); setError(''); setSuccess(''); setResult(null); setSelectedBed(null); setLoading(true)
    const payload = { user_id: Number(userId), building_id: Number(buildingId), gender: profile.gender, check_in_date: checkIn }
    if (preferences.preferred_room_type) payload.preferred_room_type = preferences.preferred_room_type
    if (preferences.monthly_budget) payload.monthly_budget = preferences.monthly_budget
    const amenities = preferences.preferred_amenities.split(',').map(value => value.trim()).filter(Boolean)
    if (amenities.length) payload.preferred_amenities = amenities
    try {
      const { data } = await apiClient.post('/recommendations/onboarding-beds', payload)
      setResult(data)
    } catch (reason) { setError(message(reason)) } finally { setLoading(false) }
  }

  async function complete(event) {
    event.preventDefault(); setError(''); setSuccess(''); setSaving(true)
    try {
      await apiClient.post('/residents/onboard-with-allocation', {
        ...profile, user_id: Number(userId), building_id: Number(buildingId), bed_id: selectedBed.bed_id,
        date_of_joining: profile.date_of_joining, check_in_date: checkIn, expected_check_out_date: checkOut,
        recommendation_token: result.recommendation_token,
        preferred_room_type: preferences.preferred_room_type || null,
        monthly_budget: preferences.monthly_budget || null,
        preferred_amenities: preferences.preferred_amenities.split(',').map(value => value.trim()).filter(Boolean),
      })
      setSuccess(`Onboarding and allocation completed for ${employees.find(item => item.id === Number(userId))?.full_name || 'the employee'}.`)
      setResult(null); setSelectedBed(null)
    } catch (reason) { setError(message(reason)); setResult(null); setSelectedBed(null) }
    finally { setSaving(false) }
  }

  return <div className="space-y-6">
    <header>
      <p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Staff onboarding</p>
      <h1 className="mt-2 text-3xl font-bold">New employee bed recommendation</h1>
      <p className="mt-2 max-w-3xl text-slate-600">Choose an eligible account and authorized building. Review a recommendation, then confirm the employee details and allocation.</p>
    </header>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
    {success && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">{success}</p>}
    <form onSubmit={recommend} className="grid gap-4 rounded-xl border bg-white p-5 sm:grid-cols-2">
      <label className="space-y-1 text-sm font-semibold">Building<select required aria-label="Building" className={inputClass} value={buildingId} onChange={event => { setEmployees([]); setUserId(''); setEmployeeLoading(Boolean(event.target.value)); setResult(null); setSelectedBed(null); setBuildingId(event.target.value); setError('') }}><option value="">Select building</option>{buildings.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label className="space-y-1 text-sm font-semibold">Eligible employee<select required aria-label="Eligible employee" className={inputClass} value={userId} onChange={event => { setUserId(event.target.value); setResult(null); setSelectedBed(null) }}><option value="">Select employee account</option>{employees.map(item => <option key={item.id} value={item.id}>{residentOptionLabel(item)}</option>)}</select><span className="block text-xs font-normal text-slate-500">Only eligible Resident accounts are listed; Managers see accounts assigned to this building.</span>{employeeLoading && <span role="status" className="block text-xs text-slate-500">Loading eligible accounts…</span>}{buildingId && !employeeLoading && employees.length === 0 && <span className="block text-xs text-slate-600">No eligible accounts are available for this building.</span>}</label>
      <label className="space-y-1 text-sm font-semibold">Gender for accommodation policy<select required aria-label="Gender" className={inputClass} value={profile.gender} onChange={event => changeProfile('gender', event.target.value)}><option value="">Select</option><option>Female</option><option>Male</option><option>Other</option></select></label>
      <label className="space-y-1 text-sm font-semibold">Check-in date<input required aria-label="Check-in date" type="date" className={inputClass} value={checkIn} onChange={event => { setCheckIn(event.target.value); setResult(null); setSelectedBed(null) }}/></label>
      <label className="space-y-1 text-sm font-semibold">Preferred room type<select aria-label="Preferred room type" className={inputClass} value={preferences.preferred_room_type} onChange={event => { setPreferences({ ...preferences, preferred_room_type: event.target.value }); setResult(null); setSelectedBed(null) }}><option value="">No preference</option>{['Single', 'Double', 'Triple', 'Shared'].map(item => <option key={item}>{item}</option>)}</select></label>
      <label className="space-y-1 text-sm font-semibold">Monthly rent budget<input aria-label="Monthly rent budget" type="number" min="0.01" step="0.01" className={inputClass} value={preferences.monthly_budget} onChange={event => { setPreferences({ ...preferences, monthly_budget: event.target.value }); setResult(null); setSelectedBed(null) }}/></label>
      <label className="space-y-1 text-sm font-semibold sm:col-span-2">Preferred amenities<input aria-label="Preferred amenities" className={inputClass} placeholder="Comma-separated, optional" value={preferences.preferred_amenities} onChange={event => { setPreferences({ ...preferences, preferred_amenities: event.target.value }); setResult(null); setSelectedBed(null) }}/></label>
      <button disabled={loading || !userId || !profile.gender} className="justify-self-start rounded-lg bg-emerald-800 px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50">{loading ? 'Finding beds…' : 'Find recommended beds'}</button>
    </form>
    {loading && <p role="status">Checking availability, maintenance, policy, and rent…</p>}
    {result && <section className="space-y-4" aria-label="New employee recommendations">
      <h2 className="text-xl font-bold">Recommended beds</h2>
      {result.message && <p role="status" className="rounded-lg bg-slate-100 p-4 text-sm">{result.message}</p>}
      {result.recommendations.map(item => <article key={item.bed_id} className={`rounded-xl border bg-white p-5 ${selectedBed?.bed_id === item.bed_id ? 'border-emerald-700 ring-2 ring-emerald-200' : ''}`}>
        <div className="flex flex-wrap items-start justify-between gap-3"><div><h3 className="font-bold">{item.building_name} · {item.floor_name} · Room {item.room_number} · Bed {item.bed_number}</h3><p className="text-sm text-slate-600">Monthly rent: {item.monthly_rent == null ? 'Not configured' : `₹${Number(item.monthly_rent).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`}</p></div><span className="font-bold">{item.score}/100</span></div>
        <ul className="mt-2 list-inside list-disc text-sm text-slate-700">{item.explanation.map((why, index) => <li key={index}>{why}</li>)}</ul>
        <button type="button" onClick={() => { setSelectedBed(item); setSuccess('') }} className="mt-3 rounded border border-emerald-800 px-3 py-2 text-sm font-semibold text-emerald-900">{selectedBed?.bed_id === item.bed_id ? 'Selected bed' : 'Select this bed'}</button>
      </article>)}
    </section>}
    {selectedBed && <form onSubmit={complete} className="grid gap-4 rounded-xl border border-emerald-200 bg-white p-5 sm:grid-cols-2">
      <h2 className="text-lg font-bold sm:col-span-2">Confirm onboarding for selected bed</h2>
      {profileFields.filter(([key]) => key !== 'gender').map(([key, title]) => <label key={key} className="space-y-1 text-sm font-semibold">{title}<input required aria-label={title} className={inputClass} value={profile[key]} onChange={event => setProfile(current => ({ ...current, [key]: event.target.value }))}/></label>)}
      <label className="space-y-1 text-sm font-semibold">Date of joining<input required aria-label="Date of joining" type="date" className={inputClass} value={profile.date_of_joining || ''} onChange={event => setProfile(current => ({ ...current, date_of_joining: event.target.value }))}/></label>
      <label className="space-y-1 text-sm font-semibold">Expected check-out date<input required aria-label="Expected check-out date" type="date" className={inputClass} min={checkIn} value={checkOut} onChange={event => setCheckOut(event.target.value)}/></label>
      <p className="text-sm text-slate-600 sm:col-span-2">Final confirmation rechecks this bed before creating the profile and allocation. No allocation is made until you confirm.</p>
      <button disabled={saving || !checkOut} className="justify-self-start rounded-lg bg-emerald-800 px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50">{saving ? 'Completing…' : 'Confirm onboarding and allocation'}</button>
    </form>}
  </div>
}
