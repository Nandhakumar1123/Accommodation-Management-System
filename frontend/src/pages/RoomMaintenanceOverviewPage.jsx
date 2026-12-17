import { Fragment, useEffect, useState } from 'react'
import apiClient from '../services/apiClient.js'

const field = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm'
const priorities = ['Low', 'Medium', 'High', 'Urgent']
const statuses = ['Open', 'Assigned', 'In Progress']
const badgeColors = {
  Low: 'bg-slate-100 text-slate-700',
  Medium: 'bg-blue-100 text-blue-800',
  High: 'bg-orange-100 text-orange-800',
  Urgent: 'bg-rose-100 text-rose-800',
}

function apiError(error) {
  const detail = error.response?.data?.detail
  return Array.isArray(detail) ? detail.map(item => item.msg).join(', ') : detail || 'Could not load room maintenance.'
}

function Badge({ value }) {
  return <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ${badgeColors[value] || 'bg-slate-100 text-slate-700'}`}>{value}</span>
}

export default function RoomMaintenanceOverviewPage() {
  const [buildings, setBuildings] = useState([])
  const [filters, setFilters] = useState({ building_id: '', maintenance_status: '', priority: '', search: '' })
  const [applied, setApplied] = useState({})
  const [result, setResult] = useState({ items: [], total: 0, pages: 0 })
  const [page, setPage] = useState(1)
  const [expandedRoomId, setExpandedRoomId] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    apiClient.get('/properties/buildings')
      .then(({ data }) => { if (active) setBuildings(data) })
      .catch(reason => { if (active) setError(apiError(reason)) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    let active = true
    apiClient.get('/maintenance/rooms-overview', {
      params: { ...applied, page, page_size: 12 },
    })
      .then(({ data }) => { if (active) { setResult(data); setError('') } })
      .catch(reason => { if (active) setError(apiError(reason)) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [applied, page])

  function applyFilters(event) {
    event.preventDefault()
    setError('')
    setLoading(true)
    setExpandedRoomId(null)
    setPage(1)
    setApplied(Object.fromEntries(Object.entries(filters).filter(([, value]) => value)))
  }

  return <div className="space-y-6">
    <header>
      <p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Property operations</p>
      <h1 className="mt-2 text-3xl font-bold">Room maintenance overview</h1>
      <p className="mt-2 text-slate-600">Rooms with open, assigned, or in-progress maintenance requests.</p>
    </header>

    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}

    <form onSubmit={applyFilters} className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-2 lg:grid-cols-4">
      <select aria-label="Filter building" className={field} value={filters.building_id} onChange={event => setFilters({ ...filters, building_id: event.target.value })}>
        <option value="">All accessible buildings</option>
        {buildings.map(building => <option key={building.id} value={building.id}>{building.name}</option>)}
      </select>
      <select aria-label="Filter maintenance status" className={field} value={filters.maintenance_status} onChange={event => setFilters({ ...filters, maintenance_status: event.target.value })}>
        <option value="">All unresolved statuses</option>
        {statuses.map(status => <option key={status}>{status}</option>)}
      </select>
      <select aria-label="Filter priority" className={field} value={filters.priority} onChange={event => setFilters({ ...filters, priority: event.target.value })}>
        <option value="">All priorities</option>
        {priorities.map(priority => <option key={priority}>{priority}</option>)}
      </select>
      <input aria-label="Search room number" className={field} placeholder="Search room number" maxLength="100" value={filters.search} onChange={event => setFilters({ ...filters, search: event.target.value })} />
      <button className="rounded-lg border border-emerald-800 px-4 py-2 text-sm font-semibold text-emerald-800 sm:col-span-2 lg:col-span-4">Apply filters</button>
    </form>

    <section className="overflow-hidden rounded-xl border border-slate-200 bg-white">
      {loading ? <p className="p-8 text-slate-500">Loading room maintenance…</p> : result.items.length === 0 ? (
        <div className="p-8"><h2 className="font-semibold">No rooms with unresolved requests</h2><p className="mt-1 text-sm text-slate-500">Resolved and closed requests are excluded from this overview.</p></div>
      ) : <>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500"><tr><th className="px-4 py-3">Building</th><th className="px-4 py-3">Floor</th><th className="px-4 py-3">Room</th><th className="px-4 py-3">Unresolved requests</th><th className="px-4 py-3">Highest priority</th><th className="px-4 py-3">Maintenance status</th><th className="px-4 py-3">Room status</th><th className="px-4 py-3">Details</th></tr></thead>
            <tbody className="divide-y divide-slate-100">{result.items.map(room => <Fragment key={room.room_id}>
              <tr key={`room-${room.room_id}`} className="hover:bg-slate-50">
                <td className="px-4 py-4">{room.building_name}</td><td className="px-4 py-4">{room.floor_number}</td><td className="px-4 py-4 font-semibold">{room.room_number}</td><td className="px-4 py-4">{room.unresolved_request_count}</td><td className="px-4 py-4"><Badge value={room.highest_unresolved_priority} /></td><td className="px-4 py-4">{room.maintenance_status}</td><td className="px-4 py-4">{room.room_status}</td>
                <td className="px-4 py-4"><button className="font-semibold text-emerald-800 hover:underline" aria-expanded={expandedRoomId === room.room_id} onClick={() => setExpandedRoomId(expandedRoomId === room.room_id ? null : room.room_id)}>{expandedRoomId === room.room_id ? 'Hide requests' : 'View requests'}</button></td>
              </tr>
              {expandedRoomId === room.room_id && <tr key={`details-${room.room_id}`}><td colSpan="8" className="bg-slate-50 px-4 py-4"><ul className="space-y-3">{room.requests.map(request => <li key={request.id} className="rounded-lg border border-slate-200 bg-white p-4"><div className="flex flex-wrap items-center gap-2"><span className="font-semibold">Request #{request.id}: {request.title}</span><Badge value={request.priority} /><span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold">{request.status}</span></div><p className="mt-2 text-sm text-slate-700">{request.description}</p><p className="mt-2 text-xs text-slate-500">Created {new Date(request.created_at).toLocaleString()} · Assigned to {request.assigned_staff_name || 'Unassigned'}</p></li>)}</ul></td></tr>}
            </Fragment>)}</tbody>
          </table>
        </div>
        <footer className="flex flex-wrap items-center justify-between gap-3 border-t px-4 py-3 text-sm text-slate-600"><span>{result.total} rooms · Page {page} of {Math.max(result.pages, 1)}</span><div className="flex gap-2"><button className="rounded border px-3 py-1.5 disabled:opacity-40" disabled={page <= 1} onClick={() => { setLoading(true); setExpandedRoomId(null); setPage(page - 1) }}>Previous</button><button className="rounded border px-3 py-1.5 disabled:opacity-40" disabled={page >= result.pages} onClick={() => { setLoading(true); setExpandedRoomId(null); setPage(page + 1) }}>Next</button></div></footer>
      </>}
    </section>
  </div>
}
