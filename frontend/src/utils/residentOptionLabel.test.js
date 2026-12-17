import { describe, expect, it } from 'vitest'
import { residentOptionLabel } from './residentOptionLabel.js'

describe('residentOptionLabel', () => {
  it('uses names and employee IDs from nested and top-level API shapes', () => {
    expect(residentOptionLabel({ user: { full_name: 'Asha Rao' }, employee_id: 'EMP-7' }))
      .toBe('Asha Rao · EMP-7')
    expect(residentOptionLabel({ full_name: 'Asha Rao', employee_id: 'EMP-7' }))
      .toBe('Asha Rao · EMP-7')
    expect(residentOptionLabel({ full_name: 'Asha Rao', id: 7 }))
      .toBe('Asha Rao · #7')
  })

  it('falls back to available identifiers when a name is missing', () => {
    expect(residentOptionLabel({ employee_id: 'EMP-7' })).toBe('Resident · EMP-7')
    expect(residentOptionLabel({ id: 8 })).toBe('Resident #8')
    expect(residentOptionLabel({})).toBe('Resident name unavailable')
  })
})
