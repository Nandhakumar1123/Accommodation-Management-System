import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth.js'
import { dashboardPathForRole } from '../auth/roles.js'

export default function UnauthorizedPage() {
  const { user } = useAuth()
  return <section className="mx-auto max-w-xl rounded-xl border bg-white p-8 text-center">
    <p className="text-xs font-bold uppercase tracking-[.2em] text-rose-700">Access denied</p>
    <h1 className="mt-3 text-3xl font-bold">Unauthorized access</h1>
    <p className="mt-3 text-slate-600">Your account does not have permission to view this page.</p>
    <Link className="mt-6 inline-block rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white" to={user ? dashboardPathForRole(user.role) : '/login'}>Return to your workspace</Link>
  </section>
}
