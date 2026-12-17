import React, { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth.js'
import { dashboardPathForRole } from '../auth/roles.js'
import { getApiErrorMessage } from '../utils/errors.js'

function LoginPage() {
  const { login, isLoading } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [form, setForm] = useState({ email: '', password: '' })
  const [error, setError] = useState('')

  function updateField(event) {
    setForm((current) => ({ ...current, [event.target.name]: event.target.value }))
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    try {
      const user = await login(form)
      navigate(location.state?.from?.pathname || dashboardPathForRole(user.role), { replace: true })
    } catch (requestError) {
      setError(getApiErrorMessage(requestError))
    }
  }

  return (
    <section className="mx-auto my-auto w-full max-w-md rounded-3xl border border-[#e3ebe6] bg-white p-6 shadow-[0_18px_50px_rgba(20,40,36,0.06)] sm:p-8">
      <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-[#176f65]">Accommodation account</p>
      <h1 className="mt-3 text-3xl font-semibold tracking-[-0.03em]">Log in</h1>
      <p className="mt-2 text-sm leading-6 text-[#60716b]">Access your accommodation workspace.</p>
      {location.state?.registered && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">Resident account created successfully. You can now log in.</p>}
      <form className="mt-8 space-y-5" onSubmit={handleSubmit}>
        <label className="block text-sm font-semibold" htmlFor="login-email">
          Email
          <input className="mt-2 min-h-11 w-full border border-[#ccd8d1] bg-white px-3 outline-none focus:border-[#176f65] focus:ring-2 focus:ring-[#176f65]/20" id="login-email" name="email" type="email" autoComplete="email" required value={form.email} onChange={updateField} />
        </label>
        <label className="block text-sm font-semibold" htmlFor="login-password">
          Password
          <input className="mt-2 min-h-11 w-full border border-[#ccd8d1] bg-white px-3 outline-none focus:border-[#176f65] focus:ring-2 focus:ring-[#176f65]/20" id="login-password" name="password" type="password" autoComplete="current-password" required value={form.password} onChange={updateField} />
        </label>
        {error && <p className="text-sm text-[#a14639]" role="alert">{error}</p>}
        <button className="min-h-11 w-full bg-[#176f65] px-4 text-sm font-bold text-white hover:bg-[#10584f] disabled:cursor-wait disabled:opacity-60" disabled={isLoading} type="submit">
          {isLoading ? 'Signing in…' : 'Log in'}
        </button>
      </form>
      <p className="mt-6 text-sm text-[#60716b]">New here? <Link className="font-bold text-[#176f65] underline underline-offset-4" to="/register">Create a Resident account</Link></p>
    </section>
  )
}

export default LoginPage
