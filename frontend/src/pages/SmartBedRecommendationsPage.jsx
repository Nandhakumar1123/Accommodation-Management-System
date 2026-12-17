import { useEffect, useState } from 'react'
import apiClient from '../services/apiClient.js'
import { USER_ROLES } from '../auth/roles.js'
import { useAuth } from '../hooks/useAuth.js'
import { residentOptionLabel } from '../utils/residentOptionLabel.js'

const field = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm'
const roomTypes = ['Single', 'Double', 'Triple', 'Shared']

function apiError(error, fallback) {
  const detail = error.response?.data?.detail
  return Array.isArray(detail) ? detail.map(item => item.msg).join(', ') : detail || fallback
}

function BedCard({ recommendation }) {
  return (
    <article className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold">
            {recommendation.building_name} → {recommendation.floor_name} → Room {recommendation.room_number} → Bed {recommendation.bed_number}
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            {recommendation.room_type} · {recommendation.occupied_beds}/{recommendation.capacity} occupied
          </p>
        </div>
        <span className="rounded-full bg-emerald-100 px-3 py-1 text-sm font-bold text-emerald-800">
          {recommendation.score}/100
        </span>
      </header>
      <p className="mt-4 text-sm font-semibold">
        Monthly rent: {recommendation.monthly_rent == null ? 'Not configured' : `₹${Number(recommendation.monthly_rent).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`}
      </p>
      <h3 className="mt-4 text-xs font-bold uppercase tracking-wide text-slate-500">Why this bed</h3>
      <ul className="mt-2 list-inside list-disc space-y-1 text-sm text-slate-700">
        {recommendation.explanation.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}
      </ul>
      {recommendation.preference_mismatches.length > 0 && (
        <div className="mt-4 rounded-lg bg-amber-50 p-3">
          <h3 className="text-xs font-bold uppercase tracking-wide text-amber-900">Preference differences</h3>
          <ul className="mt-1 list-inside list-disc space-y-1 text-sm text-amber-900">
            {recommendation.preference_mismatches.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}
          </ul>
        </div>
      )}
      <details className="mt-4 text-sm">
        <summary className="cursor-pointer font-semibold text-emerald-800">Score breakdown</summary>
        <ul className="mt-2 space-y-1 text-slate-600">
          {recommendation.score_breakdown.map(item => (
            <li key={item.criterion}>{item.criterion}: {item.points_awarded}/{item.points_possible} points — {item.explanation}</li>
          ))}
        </ul>
      </details>
    </article>
  )
}

export default function SmartBedRecommendationsPage() {
  const { user } = useAuth()
  const staff = [USER_ROLES.ADMIN, USER_ROLES.MANAGER].includes(user?.role)
  const [residents, setResidents] = useState([])
  const [buildings, setBuildings] = useState([])
  const [residentId, setResidentId] = useState('')
  const [ownResidentId, setOwnResidentId] = useState('')
  const [form, setForm] = useState({
    preferred_building_id: '',
    preferred_room_type: '',
    monthly_budget: '',
    check_in_date: '',
    preferred_amenities: '',
  })
  const [optionsLoading, setOptionsLoading] = useState(true)
  const [residentOptionsLoading, setResidentOptionsLoading] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)

  useEffect(() => {
    let active = true
    const loadOptions = staff
      ? Promise.all([
        apiClient.get('/recommendations/residents'),
        apiClient.get('/billing/buildings'),
      ]).then(([residentResponse, buildingResponse]) => {
        if (active) {
          setResidents(residentResponse.data)
          setBuildings(buildingResponse.data)
        }
      })
      : apiClient.get('/residents', { params: { page: 1, page_size: 10 } })
        .then(({ data }) => {
          if (active) setOwnResidentId(data.items[0]?.id ? String(data.items[0].id) : '')
        })
    loadOptions
      .catch(reason => { if (active) setError(apiError(reason, 'Could not load recommendation options.')) })
      .finally(() => { if (active) setOptionsLoading(false) })
    return () => { active = false }
  }, [staff])

  async function changePreferredBuilding(buildingId) {
    setForm(current => ({ ...current, preferred_building_id: buildingId }))
    if (!staff) return
    setResidentId('')
    setResidents([])
    setResidentOptionsLoading(true)
    setError('')
    try {
      const { data } = await apiClient.get('/recommendations/residents', {
        params: buildingId ? { building_id: Number(buildingId) } : {},
      })
      setResidents(data)
    } catch (reason) {
      setError(apiError(reason, 'Could not load residents for this building.'))
    } finally {
      setResidentOptionsLoading(false)
    }
  }

  async function submit(event) {
    event.preventDefault()
    setError('')
    setResult(null)
    setLoading(true)
    const selectedResidentId = staff ? residentId : ownResidentId
    const payload = { resident_id: Number(selectedResidentId) }
    if (form.preferred_building_id) payload.preferred_building_id = Number(form.preferred_building_id)
    if (form.preferred_room_type) payload.preferred_room_type = form.preferred_room_type
    if (form.monthly_budget) payload.monthly_budget = form.monthly_budget
    if (form.check_in_date) payload.check_in_date = form.check_in_date
    const amenities = form.preferred_amenities.split(',').map(item => item.trim()).filter(Boolean)
    if (amenities.length) payload.preferred_amenities = amenities
    try {
      const { data } = await apiClient.post('/recommendations/beds', payload)
      setResult(data)
    } catch (reason) {
      setError(apiError(reason, 'Could not find bed recommendations.'))
    } finally {
      setLoading(false)
    }
  }

  const selectedResidentId = staff ? residentId : ownResidentId
  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Accommodation</p>
        <h1 className="mt-2 text-3xl font-bold">Smart bed recommendations</h1>
        <p className="mt-2 max-w-3xl text-slate-600">
          Find available beds matched to your preferences. Recommendations explain their score and never include beds that violate availability, maintenance, capacity, or accommodation policies.
        </p>
      </header>
      {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
      {optionsLoading ? (
        <p role="status" className="text-slate-500">Loading recommendation options…</p>
      ) : (
        <form onSubmit={submit} className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 sm:grid-cols-2">
          {staff ? (
            <label className="space-y-1 text-sm font-semibold sm:col-span-2">
              Resident
              <select aria-label="Resident" className={field} required value={residentId} onChange={event => setResidentId(event.target.value)}>
                <option value="">Choose resident</option>
                {residents.map(item => <option key={item.id} value={item.id}>{residentOptionLabel(item)}</option>)}
              </select>
              {residentOptionsLoading && <span role="status" className="text-xs text-slate-500">Loading residents…</span>}
            </label>
          ) : (
            <p className="rounded-lg bg-slate-50 p-3 text-sm text-slate-600 sm:col-span-2">
              Recommendations will be requested for your resident profile only.
            </p>
          )}
          <label className="space-y-1 text-sm font-semibold">
            Preferred building
            <select aria-label="Preferred building" className={field} value={form.preferred_building_id} onChange={event => changePreferredBuilding(event.target.value)}>
              <option value="">No building preference</option>
              {buildings.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <label className="space-y-1 text-sm font-semibold">
            Preferred room type
            <select aria-label="Preferred room type" className={field} value={form.preferred_room_type} onChange={event => setForm({ ...form, preferred_room_type: event.target.value })}>
              <option value="">No room type preference</option>
              {roomTypes.map(type => <option key={type}>{type}</option>)}
            </select>
          </label>
          <label className="space-y-1 text-sm font-semibold">
            Monthly rent budget
            <input aria-label="Monthly rent budget" className={field} type="number" min="0.01" step="0.01" placeholder="Optional" value={form.monthly_budget} onChange={event => setForm({ ...form, monthly_budget: event.target.value })}/>
          </label>
          <label className="space-y-1 text-sm font-semibold">
            Check-in date
            <input aria-label="Check-in date" className={field} type="date" value={form.check_in_date} onChange={event => setForm({ ...form, check_in_date: event.target.value })}/>
          </label>
          <label className="space-y-1 text-sm font-semibold sm:col-span-2">
            Preferred amenities
            <input aria-label="Preferred amenities" className={field} placeholder="Comma-separated, e.g. WiFi, Desk" value={form.preferred_amenities} onChange={event => setForm({ ...form, preferred_amenities: event.target.value })}/>
          </label>
          <button
            className="justify-self-start rounded-lg bg-emerald-800 px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50"
            disabled={optionsLoading || residentOptionsLoading || loading || !selectedResidentId}
          >
            {loading ? 'Finding beds…' : 'Find recommended beds'}
          </button>
        </form>
      )}
      {loading && <p role="status" className="text-slate-500">Comparing eligible beds with resident needs…</p>}
      {result && (
        <section aria-label="Bed recommendations" className="space-y-4">
          {result.message && <p role="status" className="rounded-lg bg-slate-100 p-4 text-sm text-slate-700">{result.message}</p>}
          {result.recommendations.length === 0 ? (
            !result.message && <p className="rounded-xl border border-dashed p-8 text-slate-500">No suitable beds were found.</p>
          ) : (
            <>
              <div>
                <h2 className="text-xl font-bold">Recommended beds</h2>
                <p className="mt-1 text-sm text-slate-600">Scores are normalized across the preferences supplied and eligibility criteria.</p>
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                {result.recommendations.map(item => <BedCard key={item.bed_id} recommendation={item}/>)}
              </div>
            </>
          )}
        </section>
      )}
    </div>
  )
}
