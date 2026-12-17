import React from 'react'
import { Link } from 'react-router-dom'
import { dashboardPathForRole } from '../auth/roles.js'
import { useAuth } from '../hooks/useAuth.js'

const highlights = [
  {
    title: 'Properties and beds',
    text: 'Keep buildings, floors, rooms, and beds in one hierarchy so every assignment has a real place.',
  },
  {
    title: 'Residents and allocations',
    text: 'Move people in, transfer them, and check them out without losing the history of who stayed where.',
  },
  {
    title: 'Maintenance',
    text: 'Open requests, assign work, and follow each job from the first report through to close.',
  },
  {
    title: 'Billing',
    text: 'Set rent, raise charges, record payments, and read a resident statement from the same records.',
  },
  {
    title: 'AI search',
    text: 'Ask in plain English about beds, occupancy, maintenance, and rent. The new AI only searches records you are allowed to see.',
  },
  {
    title: 'Reports',
    text: 'Review occupancy, residents, finance, and maintenance with the filters your role can use.',
  },
]

function HomePage() {
  const { user } = useAuth()

  return (
    <div className="space-y-10">
      <section className="overflow-hidden rounded-3xl bg-[#123f38] text-white shadow-[0_24px_60px_rgba(18,63,56,0.18)]">
        <div className="grid gap-8 px-6 py-10 sm:px-10 lg:grid-cols-[minmax(0,1.2fr)_minmax(16rem,0.8fr)] lg:items-end lg:py-14">
          <div>
            <p className="text-xs font-extrabold uppercase tracking-[0.2em] text-[#b7e4d4]">Accommodation workspace</p>
            <h1 className="mt-4 max-w-xl text-4xl font-semibold leading-[1.05] tracking-[-0.045em] sm:text-5xl">
              Housing operations, with a new AI search
            </h1>
            <p className="mt-5 max-w-xl text-base leading-7 text-[#d5ebe4]">
              Assign beds, follow maintenance, and keep rent in order. Ask the new AI in everyday language when you need a record.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              {user ? (
                <Link className="inline-flex min-h-11 items-center rounded-full bg-white px-5 text-sm font-bold text-[#123f38]" to={dashboardPathForRole(user.role)}>
                  Open dashboard
                </Link>
              ) : (
                <>
                  <Link className="inline-flex min-h-11 items-center rounded-full bg-white px-5 text-sm font-bold text-[#123f38]" to="/login">
                    Log in
                  </Link>
                  <Link className="inline-flex min-h-11 items-center rounded-full border border-white/40 px-5 text-sm font-bold text-white" to="/register">
                    Create a resident account
                  </Link>
                </>
              )}
            </div>
          </div>
          <div className="rounded-2xl bg-white/10 p-5 ring-1 ring-white/15">
            <p className="text-[11px] font-extrabold uppercase tracking-[0.16em] text-[#b7e4d4]">New AI</p>
            <p className="mt-3 text-lg font-semibold leading-7">“Show available beds in North House under 8000”</p>
            <p className="mt-3 text-sm leading-6 text-[#d5ebe4]">
              AI search turns that question into filters for beds, people, maintenance, and billing.
            </p>
          </div>
        </div>
      </section>

      <section aria-label="What you can manage">
        <h2 className="text-sm font-extrabold uppercase tracking-[0.16em] text-[#176f65]">Inside the workspace</h2>
        <div className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {highlights.map((item) => (
            <article className="rounded-2xl border border-[#e3ebe6] bg-white p-5 shadow-[0_10px_30px_rgba(20,40,36,0.04)]" key={item.title}>
              <h3 className="text-base font-bold tracking-[-0.02em]">{item.title}</h3>
              <p className="mt-2 text-sm leading-6 text-[#5d6f69]">{item.text}</p>
            </article>
          ))}
        </div>
      </section>
    </div>
  )
}

export default HomePage
