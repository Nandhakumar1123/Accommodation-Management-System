import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../services/apiClient.js'
import { USER_ROLES } from '../auth/roles.js'
import { AllocationsPage, NewAllocationPage } from './AllocationsPage.jsx'

const authState=vi.hoisted(()=>({user:{role:'Admin'}}))
vi.mock('../hooks/useAuth.js',()=>({useAuth:()=>authState}))
vi.mock('../services/apiClient.js',()=>({default:{get:vi.fn(),post:vi.fn(),put:vi.fn(),patch:vi.fn()}}))

const allocation={id:4,resident_id:8,resident_name:'Asha Resident',employee_id:'EMP-8',bed_id:17,building_name:'North House',floor_name:'First Floor',room_number:'101',bed_number:'A',check_in_date:'2025-01-01',expected_check_out_date:'2027-01-01',actual_check_out_date:null,status:'Active',allocation_notes:null,allocated_by:1,allocated_by_name:'Manager',transferred_from_id:null}
const availableBed={bed_id:17,bed_number:'A',room_id:3,room_number:'101',room_type:'Shared',floor_id:2,floor_name:'First Floor',building_id:1,building_name:'North House',capacity:3}

function renderAt(path,element){return render(<MemoryRouter initialEntries={[path]}><Routes><Route path="/allocations" element={<AllocationsPage/>}/><Route path="/allocations/new" element={<NewAllocationPage/>}/><Route path="/allocations/resident/:residentId" element={<p>Resident allocation history</p>}/></Routes>{element}</MemoryRouter>)}

describe('allocation pages',()=>{
  beforeEach(()=>{vi.clearAllMocks();authState.user={role:USER_ROLES.ADMIN}})

  it('shows allocation hierarchy and operator actions',async()=>{
    apiClient.get.mockResolvedValue({data:{items:[allocation],total:1,page:1,page_size:15,pages:1}})
    renderAt('/allocations')
    expect(await screen.findByText(/North House → First Floor → Room 101 → Bed A/)).toBeInTheDocument()
    expect(screen.getByRole('link',{name:'New allocation'})).toHaveAttribute('href','/allocations/new')
    expect(screen.getByRole('link',{name:'Check out'})).toBeInTheDocument()
    expect(screen.getByRole('link',{name:'Transfer'})).toBeInTheDocument()
  })

  it('hides allocation mutation actions from Residents',async()=>{
    authState.user={role:USER_ROLES.RESIDENT}
    apiClient.get.mockResolvedValue({data:{items:[allocation],total:1,page:1,page_size:15,pages:1}})
    renderAt('/allocations')
    expect(await screen.findByText('Asha Resident')).toBeInTheDocument()
    expect(screen.queryByRole('link',{name:'New allocation'})).not.toBeInTheDocument()
    expect(screen.queryByRole('link',{name:'Check out'})).not.toBeInTheDocument()
    expect(screen.queryByRole('link',{name:'Transfer'})).not.toBeInTheDocument()
  })

  it('creates an allocation using an eligible bed and opens resident history',async()=>{
    apiClient.get.mockImplementation(path=>path==='/residents'?Promise.resolve({data:{items:[{id:8,user:{full_name:'Asha Resident'},employee_id:'EMP-8'}]}}):Promise.resolve({data:[availableBed]}))
    apiClient.post.mockResolvedValue({data:allocation})
    renderAt('/allocations/new')
    expect(await screen.findByRole('option',{name:/Asha Resident · EMP-8/})).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Resident profile'),{target:{value:'8'}})
    fireEvent.click(screen.getByRole('button',{name:'Find eligible beds'}))
    await waitFor(()=>expect(apiClient.get).toHaveBeenCalledWith('/allocations/available-beds',expect.anything()))
    await waitFor(()=>expect(screen.getByLabelText('Available bed').options.length).toBe(2))
    expect(await screen.findByRole('option',{name:/North House → First Floor → Room 101 → Bed A/})).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Available bed'),{target:{value:'17'}})
    fireEvent.change(screen.getByLabelText('Expected check-out'),{target:{value:'2027-01-01'}})
    fireEvent.submit(screen.getByRole('button',{name:'Create allocation'}).closest('form'))
    await waitFor(()=>expect(apiClient.post).toHaveBeenCalledWith('/allocations',expect.objectContaining({resident_id:8,bed_id:17})))
    expect(await screen.findByText('Resident allocation history')).toBeInTheDocument()
  })
})
