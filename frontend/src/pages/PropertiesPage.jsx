import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import apiClient from '../services/apiClient.js'
import { useAuth } from '../hooks/useAuth.js'
import { USER_ROLES } from '../auth/roles.js'

const field = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm'
function apiError(error, fallback) {
  const detail = error.response?.data?.detail
  if (Array.isArray(detail)) return detail.map(item => item.msg).join(', ')
  return detail || fallback
}

function suggestedFloorName(building, floorNumber) {
  if (!building || floorNumber === '' || !Number.isInteger(Number(floorNumber))) return ''
  const code = String(building.building_code || '').trim()
  const prefix = code ? `${code[0].toUpperCase()}${code.slice(1).toLowerCase()}` : 'Floor'
  return `${prefix}_${Number(floorNumber)}`
}

function PropertiesPage() {
  const { user } = useAuth()
  const canEdit = [USER_ROLES.ADMIN, USER_ROLES.MANAGER].includes(user?.role)
  const [buildings, setBuildings] = useState([])
  const [floors, setFloors] = useState([])
  const [rooms, setRooms] = useState([])
  const [beds, setBeds] = useState([])
  const [search, setSearch] = useState('')
  const [buildingStatus, setBuildingStatus] = useState('')
  const [roomType, setRoomType] = useState('')
  const [roomStatus, setRoomStatus] = useState('')
  const [buildingId, setBuildingId] = useState('')
  const [floorId, setFloorId] = useState('')
  const [roomId, setRoomId] = useState('')
  const [floorNumber, setFloorNumber] = useState('')
  const [floorName, setFloorName] = useState('')
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [form, setForm] = useState({ name: '', building_code: '', address: '', total_floors: 1, status: 'Active' })

  const load = useCallback(async () => {
    try {
      const [b, f, r] = await Promise.all([
        apiClient.get('/properties/buildings', { params: { search: search || undefined, status: buildingStatus || undefined } }),
        apiClient.get('/properties/floors', { params: { building_id: buildingId || undefined } }),
        apiClient.get('/properties/rooms', { params: { building_id: buildingId || undefined, floor_id: floorId || undefined, room_type: roomType || undefined, status: roomStatus || undefined } }),
      ])
      setBuildings(b.data); setFloors(f.data); setRooms(r.data)
      if (roomId) setBeds((await apiClient.get('/properties/beds', { params: { room_id: roomId } })).data)
    } catch (e) { setError(e.response?.data?.detail || 'Could not load property records.') }
    finally { setBusy(false) }
  }, [search, buildingId, floorId, roomId, buildingStatus, roomType, roomStatus])
  useEffect(() => { load() }, [load])
  useEffect(() => { if (roomId) apiClient.get('/properties/beds', { params: { room_id: roomId } }).then(r => setBeds(r.data)).catch(e => setError(e.response?.data?.detail || 'Could not load beds.')) }, [roomId])

  function changeBuilding(value) {
    setBuildingId(value)
    setFloorId('')
    setRoomId('')
    setFloorNumber('')
    setFloorName('')
  }

  const selectedBuilding = buildings.find(building => String(building.id) === buildingId)
  const configuredFloorCountValue = selectedBuilding?.total_floors
  const configuredFloorCount = configuredFloorCountValue !== null
    && configuredFloorCountValue !== undefined
    && String(configuredFloorCountValue).trim() !== ''
    && Number.isSafeInteger(Number(configuredFloorCountValue))
    && Number(configuredFloorCountValue) > 0
    ? Number(configuredFloorCountValue)
    : undefined
  const existingFloorNumbers = new Set(
    floors.filter(floor => Number(floor.building_id) === Number(buildingId)).map(floor => Number(floor.floor_number)),
  )
  const nextFloorNumber = configuredFloorCount !== undefined
    ? Array.from({ length: configuredFloorCount }, (_, index) => index)
      .find(number => !existingFloorNumbers.has(number))
    : undefined
  const displayedFloorNumber = floorNumber === '' ? nextFloorNumber ?? '' : floorNumber
  const autoFloorName = suggestedFloorName(selectedBuilding, displayedFloorNumber)
  const displayedFloorName = floorName || autoFloorName

  async function createBuilding(event) {
    event.preventDefault(); setError(''); setMessage('')
    try { await apiClient.post('/properties/buildings', { ...form, total_floors: Number(form.total_floors) }); setForm({ name: '', building_code: '', address: '', total_floors: 1, status: 'Active' }); setMessage('Building created.'); await load() }
    catch (e) { setError(e.response?.data?.detail || 'Could not create building.') }
  }
  async function addFloor(event) {
    event.preventDefault()
    const formElement = event.currentTarget
    const data = new FormData(formElement)
    const rawNumber = data.get('floor_number')
    const number = Number(rawNumber)
    const name = String(data.get('floor_name') || '').trim()
    setError('')
    setMessage('')
    if (!selectedBuilding) {
      setError('Choose a building before adding a floor.')
      return
    }
    if (rawNumber === '' || !Number.isInteger(number) || number < 0) {
      setError('Enter a floor number that is zero or greater.')
      return
    }
    if (configuredFloorCount !== undefined && number >= configuredFloorCount) {
      setError(`Floor number must be between 0 and ${configuredFloorCount - 1} for this building.`)
      return
    }
    if (existingFloorNumbers.has(number)) {
      setError('That floor number already exists in this building.')
      return
    }
    if (!name) {
      setError('Enter a floor name.')
      return
    }
    try {
      await apiClient.post('/properties/floors', {
        building_id: Number(buildingId),
        floor_number: number,
        floor_name: name,
      })
      setMessage('Floor added.')
      setFloorNumber('')
      setFloorName('')
      formElement.reset()
      await load()
    } catch (e) {
      setError(apiError(e, 'Could not add floor.'))
    }
  }
  async function addRoom(event) {
    event.preventDefault(); const formElement = event.currentTarget; const data = new FormData(formElement)
    const capacity = Number(data.get('capacity'))
    const bedNumbers = data.get('bed_numbers').split(',').map(value => value.trim()).filter(Boolean)
    if (bedNumbers.length < 2) { setError('Enter at least two initial bed numbers.'); return }
    if (bedNumbers.length > capacity) { setError('Initial bed count cannot exceed room capacity.'); return }
    if (new Set(bedNumbers).size !== bedNumbers.length) { setError('Initial bed numbers must be unique.'); return }
    setError(''); setMessage('')
    try {
      const { data: created } = await apiClient.post('/properties/rooms', {
        floor_id: Number(floorId),
        room_number: data.get('room_number'),
        room_type: data.get('room_type'),
        capacity,
        bed_numbers: bedNumbers,
        amenities: data.get('amenities').split(',').map(value => value.trim()).filter(Boolean),
        gender_policy: data.get('gender_policy'),
        status: 'Available',
      })
      setMessage('Room and its initial beds added.')
      formElement.reset()
      setBeds([])
      setRoomId(String(created.id))
    }
    catch (e) { setError(apiError(e, 'Could not add room.')) }
  }
  async function addBed(event) {
    event.preventDefault(); const formElement = event.currentTarget; const data = new FormData(formElement)
    setError(''); setMessage('')
    try { await apiClient.post('/properties/beds', { room_id: Number(roomId), bed_number: data.get('bed_number'), status: 'Available' }); setMessage('Bed added.'); formElement.reset(); await load() }
    catch (e) { setError(apiError(e, 'Could not add bed.')) }
  }
  async function remove(kind, id) {
    setError(''); setMessage('')
    try { await apiClient.delete(`/properties/${kind}/${id}`); setMessage('Record deleted.'); if (kind === 'beds') setBeds(beds.filter(x => x.id !== id)); else await load() }
    catch (e) { setError(apiError(e, 'Could not delete record.')) }
  }
  async function updateCapacity(room, capacity) {
    setError(''); setMessage('')
    try { await apiClient.patch(`/properties/rooms/${room.id}`, { capacity }); setMessage('Room capacity updated.'); await load() }
    catch (e) { setError(apiError(e, 'Could not update room capacity.')) }
  }
  async function edit(kind, item, keys) {
    const changes = {}
    for (const key of keys) {
      const value = window.prompt(`Update ${key.replaceAll('_', ' ')}`, item[key] ?? '')
      if (value === null) return
      changes[key] = ['capacity', 'floor_number', 'total_floors'].includes(key) ? Number(value) : value
    }
    setError(''); setMessage('')
    try { await apiClient.patch(`/properties/${kind}/${item.id}`, changes); setMessage('Record updated.'); await load() }
    catch (e) { setError(apiError(e, 'Could not update record.')) }
  }
  const admin = user?.role === USER_ROLES.ADMIN
  const selectedRoom = rooms.find(room => String(room.id) === roomId)
  const bedLimit = selectedRoom ? Math.min(selectedRoom.capacity, 4) : 0
  return <div className="space-y-8">
    <div className="flex flex-wrap items-end justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Property operations</p><h1 className="mt-2 text-3xl font-bold">Buildings & accommodation</h1><p className="mt-2 text-slate-600">Manage the building, floor, room and bed hierarchy.</p></div><Link className="rounded-lg border border-emerald-700 px-4 py-2 text-sm font-semibold text-emerald-800" to="/properties/hierarchy">Hierarchy view</Link></div>
    {error && <div role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</div>}{message && <div role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">{message}</div>}
    <section className="rounded-xl border border-slate-200 bg-white p-5">    <div className="flex flex-wrap gap-3"><input aria-label="Search buildings" className={field+' max-w-sm'} placeholder="Search buildings" value={search} onChange={e=>setSearch(e.target.value)} /><select aria-label="Building status" className={field+' max-w-sm'} value={buildingStatus} onChange={e=>setBuildingStatus(e.target.value)}><option value="">Any building status</option><option>Active</option><option>Inactive</option></select><select aria-label="Building" className={field+' max-w-sm'} value={buildingId} onChange={e=>changeBuilding(e.target.value)}><option value="">All buildings</option>{buildings.map(b=><option key={b.id} value={b.id}>{b.name}</option>)}</select><select aria-label="Floor" className={field+' max-w-sm'} value={floorId} onChange={e=>setFloorId(e.target.value)}><option value="">All floors</option>{floors.map(f=><option key={f.id} value={f.id}>{f.floor_name}</option>)}</select><select aria-label="Room type filter" className={field+' max-w-sm'} value={roomType} onChange={e=>setRoomType(e.target.value)}><option value="">Any room type</option><option>Single</option><option>Double</option><option>Triple</option><option>Shared</option></select><select aria-label="Room status filter" className={field+' max-w-sm'} value={roomStatus} onChange={e=>setRoomStatus(e.target.value)}><option value="">Any room status</option><option>Available</option><option>Occupied</option><option>Under Maintenance</option><option>Reserved</option></select></div>
      {busy ? <p className="py-8 text-slate-500">Loading property records…</p> : buildings.length===0 ? <p className="py-8 text-slate-500">No buildings found. Create the first building below.</p> : <div className="mt-5 divide-y divide-slate-100">{buildings.map(b=><article key={b.id} className="grid gap-3 py-4 sm:grid-cols-[1fr_auto] sm:items-center"><div><h2 className="font-bold">{b.name} <span className="font-normal text-slate-500">· {b.building_code}</span></h2><p className="text-sm text-slate-500">{b.address} · {b.total_floors} floors · {b.status}</p></div><div className="flex gap-3">{canEdit&&<button className="text-sm font-semibold text-emerald-800" onClick={()=>edit('buildings',b,['name','building_code','address','total_floors','status'])}>Edit</button>}{admin && <button className="text-sm font-semibold text-red-700" onClick={()=>remove('buildings',b.id)}>Delete</button>}</div></article>)}</div>}</section>
    {canEdit && <section className="grid gap-5 lg:grid-cols-2"><form onSubmit={createBuilding} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5"><h2 className="text-lg font-bold">Add building</h2><input className={field} placeholder="Building name" required value={form.name} onChange={e=>setForm({...form,name:e.target.value})}/><input className={field} placeholder="Building code" required value={form.building_code} onChange={e=>setForm({...form,building_code:e.target.value})}/><input className={field} placeholder="Address" required value={form.address} onChange={e=>setForm({...form,address:e.target.value})}/><input className={field} aria-label="Total floors" type="number" min="1" required value={form.total_floors} onChange={e=>setForm({...form,total_floors:e.target.value})}/><button className="rounded-lg bg-emerald-800 px-4 py-2 font-semibold text-white">Create building</button></form>
      <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-5"><form noValidate onSubmit={addFloor} className="space-y-3"><h2 className="text-lg font-bold">Add floor</h2><select aria-label="Building for floor" className={field} required value={buildingId} onChange={e=>changeBuilding(e.target.value)}><option value="">Choose building</option>{buildings.map(b=><option key={b.id} value={b.id}>{b.name}</option>)}</select><input aria-label="Floor number" aria-describedby="floor-number-help" className={field} name="floor_number" type="number" min="0" max={configuredFloorCount === undefined ? undefined : configuredFloorCount - 1} step="1" value={displayedFloorNumber} onChange={e=>{setFloorNumber(e.target.value);if(!floorName||floorName===autoFloorName)setFloorName('')}} required disabled={!selectedBuilding || (configuredFloorCount !== undefined && nextFloorNumber === undefined)}/><p id="floor-number-help" className="text-sm text-slate-500">{configuredFloorCount === undefined && selectedBuilding ? 'The configured floor count is unavailable; the server will validate this number.' : configuredFloorCount !== undefined ? `Valid floor numbers: 0–${configuredFloorCount - 1}.` : 'Choose a building to see its valid floor numbers.'}</p><input aria-label="Floor name" className={field} name="floor_name" placeholder="Floor name" value={displayedFloorName} onChange={e=>setFloorName(e.target.value)} required/><button className="rounded-lg bg-emerald-800 px-4 py-2 font-semibold text-white disabled:opacity-50" disabled={!selectedBuilding || (configuredFloorCount !== undefined && nextFloorNumber === undefined)}>Add floor</button>{selectedBuilding && configuredFloorCount !== undefined && nextFloorNumber === undefined && <p className="text-sm text-slate-500">All numbered floors for this building are already configured.</p>}</form><ul className="divide-y">{floors.map(f=><li key={f.id} className="flex justify-between py-2 text-sm">{f.floor_name} · floor {f.floor_number}<span className="flex gap-3">{canEdit&&<button className="text-emerald-800" onClick={()=>edit('floors',f,['floor_number','floor_name'])}>Edit</button>}{admin&&<button className="text-red-700" onClick={()=>remove('floors',f.id)}>Delete</button>}</span></li>)}</ul></div>
      <form onSubmit={addRoom} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5"><h2 className="text-lg font-bold">Add room</h2><p className="text-sm text-slate-600">Rooms support 2–4 beds. Add at least two bed numbers to create an operational room.</p><select aria-label="Room floor" className={field} required value={floorId} onChange={e=>setFloorId(e.target.value)}><option value="">Choose floor</option>{floors.map(f=><option key={f.id} value={f.id}>{f.floor_name}</option>)}</select><input aria-label="Room number" className={field} name="room_number" placeholder="Room number" required/><select aria-label="Room type" className={field} name="room_type"><option>Single</option><option>Double</option><option>Triple</option><option>Shared</option></select><label className="block text-sm">Bed capacity<select aria-label="Bed capacity" className={field} name="capacity" defaultValue="2"><option value="2">2 beds</option><option value="3">3 beds</option><option value="4">4 beds</option></select></label><input aria-label="Initial bed numbers" className={field} name="bed_numbers" placeholder="Initial bed numbers, comma separated (e.g. A, B)" required/><input className={field} name="amenities" placeholder="Amenities, separated by commas"/><select aria-label="Gender policy" className={field} name="gender_policy"><option>Unrestricted</option><option>Male</option><option>Female</option><option>Mixed</option></select><button className="rounded-lg bg-emerald-800 px-4 py-2 font-semibold text-white">Add room</button></form>
      <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-5"><h2 className="text-lg font-bold">Rooms and beds</h2><p className="text-sm text-slate-600">Each room must retain at least two registered beds and cannot exceed its 2–4 bed capacity.</p><div className="space-y-2">{rooms.map(r=><span key={r.id} className="inline-flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm"><button onClick={()=>setRoomId(String(r.id))}>{r.room_number} · {r.room_type} ({r.capacity})</button>{canEdit&&<label className="text-xs">Capacity<select aria-label={`Capacity for room ${r.room_number}`} className={field} value={r.capacity} onChange={e=>updateCapacity(r,Number(e.target.value))}><option value="2">2</option><option value="3">3</option><option value="4">4</option></select></label>}{canEdit&&<button aria-label={`Edit room ${r.room_number}`} className="text-emerald-800" onClick={()=>edit('rooms',r,['room_number','room_type','gender_policy','status'])}>Edit</button>}{admin && <button aria-label={`Delete room ${r.room_number}`} className="text-red-700" onClick={()=>remove('rooms',r.id)}>Delete</button>}</span>)}</div>{roomId && <><p className="text-xs text-slate-600">{selectedRoom ? `Registered beds: ${beds.length} of ${bedLimit}. A room must retain at least 2 beds.` : 'Loading room capacity…'}</p><form onSubmit={addBed} className="flex gap-2"><input aria-label="New bed number" className={field} name="bed_number" placeholder="Bed number" required disabled={!selectedRoom || beds.length >= bedLimit}/><button className="shrink-0 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50" disabled={!selectedRoom || beds.length >= bedLimit}>Add bed</button></form><ul className="divide-y">{beds.map(b=><li key={b.id} className="flex justify-between py-2 text-sm">Bed {b.bed_number} · {b.status}<span className="flex gap-3">{canEdit&&<button className="text-emerald-800" onClick={()=>edit('beds',b,['bed_number','status'])}>Edit</button>}{admin&&<button aria-label={`Delete bed ${b.bed_number}`} className="text-red-700 disabled:opacity-50" disabled={beds.length <= 2 || b.status === 'Occupied'} title={beds.length <= 2 ? 'A room must retain at least two registered beds.' : b.status === 'Occupied' ? 'Occupied beds cannot be deleted.' : undefined} onClick={()=>remove('beds',b.id)}>Delete</button>}</span></li>)}</ul></>}</div></section>}
    {!canEdit && <p className="text-sm text-slate-500">Read only access · contact an accommodation manager to request property changes.</p>}
  </div>
}
export default PropertiesPage
