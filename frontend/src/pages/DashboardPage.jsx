import React from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth.js'
import { USER_ROLES } from '../auth/roles.js'

function shortcutsFor(role) {
  if (role === USER_ROLES.RESIDENT) {
    return [
      { to: '/maintenance', label: 'Maintenance', text: 'Open a request or follow one you already sent.' },
      { to: '/billing/my', label: 'My billing', text: 'Read charges, payments, and your statement.' },
    ]
  }
  const items = [
    { to: '/properties', label: 'Properties', text: 'Review buildings, floors, rooms, and beds.' },
    { to: '/residents', label: 'Residents', text: 'Find people and keep their profiles current.' },
    { to: '/allocations', label: 'Allocations', text: 'Check someone in, transfer them, or check them out.' },
    { to: '/search', label: 'AI search', text: 'Ask the new AI about beds, occupancy, and rent.' },
  ]
  if (role === USER_ROLES.ADMIN) {
    items.push({ to: '/admin/users', label: 'User management', text: 'Create staff accounts and control who can sign in.' })
  }
  return items
}

function DashboardPage({ title }) {
  const { user } = useAuth()

  return (
    <section className="space-y-8">
      <div className="max-w-3xl">
        <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-[#176f65]">{user.role}</p>
        <h1 className="mt-3 text-3xl font-semibold tracking-[-0.03em]">{title}</h1>
        <p className="mt-4 text-sm leading-6 text-[#60716b]">Welcome, {user.full_name}. Choose a workspace to continue.</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {shortcutsFor(user.role).map((item) => (
          <Link className="rounded-2xl border border-[#e3ebe6] bg-white p-5 shadow-[0_10px_30px_rgba(20,40,36,0.04)] transition-colors hover:border-[#123f38]" key={item.to} to={item.to}>
            <h2 className="text-base font-bold">{item.label}</h2>
            <p className="mt-2 text-sm leading-6 text-[#5d6f69]">{item.text}</p>
          </Link>
        ))}
      </div>
    </section>
  )
}

export default DashboardPage