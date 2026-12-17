import { useEffect, useState } from 'react'
import apiClient from '../services/apiClient.js'

export default function AuditLogsPage() {
  const [filters, setFilters] = useState({ date_from: '', date_to: '', actor_id: '', action: '', entity_type: '' })
  const [page, setPage] = useState(1)
  const [data, setData] = useState({ items: [], total: 0, pages: 0 })
  const [loadedKey, setLoadedKey] = useState('')
  const [errorState, setErrorState] = useState(null)
  const requestKey = JSON.stringify({ filters, page })
  const error = errorState?.key === requestKey ? errorState.message : ''
  useEffect(() => {
    let active = true
    async function fetchLogs() {
      try {
        const params = Object.fromEntries(Object.entries({ ...filters, page, page_size: 25 }).filter(([, value]) => value !== ''))
        const response = await apiClient.get('/audit-logs', { params })
        if (active) {
          setData(response.data)
          setLoadedKey(requestKey)
        }
      } catch (reason) {
        if (active) setErrorState({ key: requestKey, message: reason.response?.data?.detail || 'Could not load audit logs.' })
      }
    }
    fetchLogs()
    return () => { active = false }
  }, [filters, page, requestKey])
  const loading = loadedKey !== requestKey && !error
  function updateFilter(event) { setFilters(current => ({ ...current, [event.target.name]: event.target.value })); setPage(1) }
  return <section>
    <div className="mb-8"><p className="text-sm font-bold uppercase tracking-widest text-emerald-800">Administration</p><h1 className="mt-2 text-3xl font-bold">Audit logs</h1><p className="mt-2 text-slate-600">Review recorded changes across your authorized buildings.</p></div>
    <div className="mb-5 grid gap-3 rounded-xl border bg-white p-4 sm:grid-cols-2 lg:grid-cols-5">
      <label className="text-sm">From<input aria-label="From date" className="mt-1 block w-full rounded border p-2" type="date" name="date_from" value={filters.date_from} onChange={updateFilter}/></label>
      <label className="text-sm">To<input aria-label="To date" className="mt-1 block w-full rounded border p-2" type="date" name="date_to" value={filters.date_to} onChange={updateFilter}/></label>
      <label className="text-sm">Actor ID<input aria-label="Actor ID" className="mt-1 block w-full rounded border p-2" type="number" name="actor_id" value={filters.actor_id} onChange={updateFilter}/></label>
      <label className="text-sm">Action<input aria-label="Action" className="mt-1 block w-full rounded border p-2" placeholder="Search action" name="action" value={filters.action} onChange={updateFilter}/></label>
      <label className="text-sm">Entity type<select aria-label="Entity type" className="mt-1 block w-full rounded border p-2" name="entity_type" value={filters.entity_type} onChange={updateFilter}><option value="">All entities</option>{['resident', 'property', 'allocation', 'billing', 'maintenance', 'user', 'permission'].map(x => <option key={x}>{x}</option>)}</select></label>
    </div>
    {loading ? <p className="rounded-xl bg-white p-8 text-center" role="status">Loading audit logs…</p> : error ? <p className="rounded-xl bg-red-50 p-5 text-red-800" role="alert">{error}</p> : data.items.length === 0 ? <p className="rounded-xl bg-white p-8 text-center text-slate-600">No activity found.</p> : <div className="overflow-x-auto rounded-xl border bg-white"><table className="w-full text-left text-sm"><thead className="bg-slate-50"><tr>{['Date and time', 'Actor', 'Action', 'Affected entity', 'Description', 'Changes'].map(x => <th className="p-3" key={x}>{x}</th>)}</tr></thead><tbody className="divide-y">{data.items.map(row => <tr key={row.id}><td className="whitespace-nowrap p-3">{new Date(row.created_at).toLocaleString()}</td><td className="p-3">{row.actor_name}</td><td className="p-3">{row.action_type}</td><td className="p-3">{row.entity_type} {row.entity_id ?? ''}</td><td className="p-3">{row.description}</td><td className="max-w-xs p-3"><pre className="whitespace-pre-wrap text-xs">{row.changes ? JSON.stringify(row.changes, null, 2) : '—'}</pre></td></tr>)}</tbody></table></div>}
    <div className="mt-4 flex items-center justify-between"><span className="text-sm text-slate-600">{data.total || 0} events</span><div className="flex gap-2"><button className="rounded border bg-white px-3 py-2 disabled:opacity-50" disabled={page <= 1 || loading} onClick={() => setPage(x => x - 1)}>Previous</button><span className="px-2 py-2 text-sm">Page {page} of {Math.max(data.pages || 0, 1)}</span><button className="rounded border bg-white px-3 py-2 disabled:opacity-50" disabled={page >= (data.pages || 0) || loading} onClick={() => setPage(x => x + 1)}>Next</button></div></div>
  </section>
}
