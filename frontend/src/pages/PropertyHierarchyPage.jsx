import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import apiClient from '../services/apiClient.js'

function PropertyHierarchyPage() {
  const [items, setItems] = useState([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    apiClient.get('/properties/hierarchy').then(response => setItems(response.data))
      .catch(reason => setError(reason.response?.data?.detail || 'Could not load the property hierarchy.'))
      .finally(() => setLoading(false))
  }, [])
  return <div className="space-y-6"><Link className="text-sm font-semibold text-emerald-800" to="/properties">← Property management</Link><header><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Property directory</p><h1 className="mt-2 text-3xl font-bold">Accommodation hierarchy</h1><p className="mt-2 text-slate-600">Buildings contain floors, floors contain rooms, and rooms contain beds.</p></header>{error&&<p role="alert" className="rounded-lg bg-red-50 p-3 text-red-800">{error}</p>}{loading?<p className="text-slate-500">Loading hierarchy…</p>:items.length===0?<p className="rounded-xl border border-dashed p-8 text-slate-500">No properties have been added yet.</p>:<div className="space-y-4">{items.map(({building,floors})=><section key={building.id} className="rounded-xl border border-slate-200 bg-white p-5"><h2 className="text-xl font-bold">{building.name} <span className="text-sm font-normal text-slate-500">{building.building_code} · {building.status}</span></h2><p className="mt-1 text-sm text-slate-500">{building.address}</p><div className="mt-5 space-y-3 border-l-2 border-emerald-100 pl-4">{floors.map(({floor,rooms})=><article key={floor.id}><h3 className="font-semibold">{floor.floor_name} <span className="font-normal text-slate-500">· Floor {floor.floor_number}</span></h3><div className="mt-2 grid gap-2 sm:grid-cols-2">{rooms.map(({room,beds})=><div key={room.id} className="rounded-lg bg-slate-50 p-3"><p className="font-medium">Room {room.room_number} · {room.room_type}</p><p className="mt-1 text-xs text-slate-500">{room.status} · Capacity {room.capacity} · {room.gender_policy}</p><p className="mt-2 text-xs text-slate-600">{beds.length ? beds.map(b=>`Bed ${b.bed_number} (${b.status})`).join(' · ') : 'No beds registered'}</p></div>)}</div></article>)}</div></section>)}</div>}</div>
}
export default PropertyHierarchyPage
