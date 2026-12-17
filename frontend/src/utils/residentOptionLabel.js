export function residentOptionLabel(resident) {
  const name = [resident?.user?.full_name, resident?.full_name, resident?.resident_name]
    .find(value => typeof value === 'string' && value.trim())
    ?.trim()
  const employeeId = typeof resident?.employee_id === 'string' ? resident.employee_id.trim() : ''
  const id = resident?.id
  const identifier = employeeId || (id !== undefined && id !== null ? `#${id}` : '')

  if (name) return identifier ? `${name} · ${identifier}` : name
  if (employeeId) return `Resident · ${employeeId}`
  if (id !== undefined && id !== null) return `Resident #${id}`
  return 'Resident name unavailable'
}
