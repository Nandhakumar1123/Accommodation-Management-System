import React, { useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth.js'
import { dashboardPathForRole, USER_ROLES } from '../auth/roles.js'
import NotificationBell from '../components/NotificationBell.jsx'

function navigationFor(user) {
  const staff = user.role !== USER_ROLES.RESIDENT
  const lead = [USER_ROLES.ADMIN, USER_ROLES.MANAGER].includes(user.role)
  const groups = [
    {
      label: 'Overview',
      items: [
        { to: dashboardPathForRole(user.role), label: 'Dashboard', end: true },
        { to: '/ai-operations', label: 'AI operations' },
      ],
    },
  ]

  if (staff) {
    groups.push({
      label: 'Housing',
      items: [
        { to: '/properties', label: 'Properties' },
        { to: '/residents', label: 'Residents' },
        { to: '/allocations', label: 'Allocations' },
      ],
    })
  }

  groups.push({
    label: 'Upkeep',
    items: [
      { to: '/maintenance', label: 'Maintenance', end: true },
      ...(lead ? [{ to: '/maintenance/rooms', label: 'Room maintenance' }] : []),
    ],
  })

  if (staff) {
    groups.push({
      label: 'AI',
      items: [
        { to: '/recommendations/beds', label: 'Bed recommendations' },
        { to: '/search', label: 'AI search' },
        ...(lead
          ? [
              { to: '/occupancy', label: 'Occupancy forecasting' },
              { to: '/onboarding/recommend-bed', label: 'New employee bed' },
            ]
          : []),
      ],
    })
  }

  groups.push({
    label: 'Finance',
    items: [
      { to: user.role === USER_ROLES.RESIDENT ? '/billing/my' : '/billing', label: 'Billing', end: user.role !== USER_ROLES.RESIDENT },
      ...(lead ? [{ to: '/reports', label: 'Reports' }] : []),
    ],
  })

  if (lead) {
    groups.push({
      label: 'Controls',
      items: [
        { to: '/audit-logs', label: 'Audit logs' },
        ...(user.role === USER_ROLES.ADMIN ? [{ to: '/admin/users', label: 'User management' }] : []),
      ],
    })
  }

  return groups
}

function NavItem({ item, onNavigate }) {
  return (
    <NavLink
      className={({ isActive }) => `block rounded-xl px-3 py-2 text-sm font-semibold transition-colors ${isActive ? 'bg-[#123f38] text-white' : 'text-[#3c524c] hover:bg-[#e7f3ee] hover:text-[#123f38]'}`}
      end={item.end}
      onClick={onNavigate}
      to={item.to}
    >
      {item.label}
    </NavLink>
  )
}

function AppLayout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [menuOpen, setMenuOpen] = useState(false)
  const groups = user ? navigationFor(user) : []

  function handleLogout() {
    logout()
    setMenuOpen(false)
    navigate('/login', { replace: true })
  }

  function closeMenu() {
    setMenuOpen(false)
  }

  return (
    <div className="min-h-screen bg-[#f4f7f4] text-[#172a26]">
      <header className="sticky top-0 z-40 border-b border-[#e1eae4] bg-white/95 backdrop-blur">
        <div className="flex items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            {user && (
              <button
                aria-expanded={menuOpen}
                aria-label={menuOpen ? 'Close menu' : 'Open menu'}
                className="grid size-10 place-items-center rounded-xl border border-[#d7e3dc] text-[#123f38] lg:hidden"
                onClick={() => setMenuOpen((open) => !open)}
                type="button"
              >
                <span aria-hidden="true" className="flex w-4 flex-col gap-1">
                  <span className="h-0.5 bg-current" />
                  <span className="h-0.5 bg-current" />
                  <span className="h-0.5 bg-current" />
                </span>
              </button>
            )}
            <NavLink className="flex items-center gap-3" onClick={closeMenu} to="/">
              <span className="grid size-10 place-items-center rounded-2xl bg-[#123f38] text-sm font-extrabold text-white">A</span>
              <span className="leading-tight">
                <span className="block text-sm font-extrabold tracking-[-0.02em]">Accommodation</span>
                <span className="block text-[11px] font-semibold uppercase tracking-[0.14em] text-[#6d8079]">Management</span>
              </span>
            </NavLink>
          </div>

          {user ? (
            <div className="flex items-center gap-2 sm:gap-3">
              <NotificationBell />
              <div className="hidden text-right sm:block">
                <p className="text-sm font-bold leading-4">{user.full_name}</p>
                <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#6d8079]">{user.role}</p>
              </div>
              <button className="rounded-full border border-[#d7e3dc] px-3 py-2 text-sm font-bold text-[#3c524c] hover:border-[#123f38] hover:text-[#123f38]" onClick={handleLogout} type="button">
                Log out
              </button>
            </div>
          ) : (
            <nav className="flex items-center gap-2" aria-label="Account">
              <NavLink className="rounded-full px-3 py-2 text-sm font-bold text-[#3c524c] hover:text-[#123f38]" to="/login">Log in</NavLink>
              <NavLink className="rounded-full bg-[#123f38] px-4 py-2 text-sm font-bold text-white" to="/register">Register</NavLink>
            </nav>
          )}
        </div>
      </header>

      <div className="lg:flex">
        {user && (
          <>
            {menuOpen && (
              <button aria-label="Close menu" className="fixed inset-0 z-30 bg-[#172a26]/40 lg:hidden" onClick={closeMenu} type="button" />
            )}
            <aside className={`${menuOpen ? 'translate-x-0' : '-translate-x-full'} fixed bottom-0 left-0 top-[65px] z-30 w-72 overflow-y-auto border-r border-[#e1eae4] bg-white px-4 py-5 transition-transform lg:static lg:z-0 lg:w-64 lg:shrink-0 lg:translate-x-0`}>
              <nav aria-label="Main navigation" className="space-y-6">
                {groups.map((group) => (
                  <div key={group.label}>
                    <p className="px-3 text-[11px] font-extrabold uppercase tracking-[0.16em] text-[#7d9089]">{group.label}</p>
                    <div className="mt-2 space-y-1">
                      {group.items.map((item) => (
                        <NavItem item={item} key={item.to} onNavigate={closeMenu} />
                      ))}
                    </div>
                  </div>
                ))}
              </nav>
            </aside>
          </>
        )}
        <main className={`min-w-0 flex-1 px-4 py-8 sm:px-8 sm:py-10 ${user ? '' : 'flex min-h-[calc(100vh-4.5rem)] flex-col'}`}>
          <Outlet />
        </main>
      </div>
    </div>
  )
}

export default AppLayout
