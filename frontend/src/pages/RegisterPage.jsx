import React, { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth.js'
import { getApiErrorMessage } from '../utils/errors.js'

function RegisterPage() {
  const { register, isLoading } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ full_name: '', email: '', mobile_number: '', password: '' })
  const [error, setError] = useState('')

  function updateField(event) {
    setForm((current) => ({ ...current, [event.target.name]: event.target.value }))
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    try {
      await register(form)
      navigate('/login', { replace: true, state: { registered: true } })
    } catch (requestError) {
      setError(getApiErrorMessage(requestError))
    }
  }

  return (
    <section className="mx-auto my-auto w-full max-w-md rounded-3xl border border-[#e3ebe6] bg-white p-6 shadow-[0_18px_50px_rgba(20,40,36,0.06)] sm:p-8">
      <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-[#176f65]">Accommodation account</p>
      <h1 className="mt-3 text-3xl font-semibold tracking-[-0.03em]">Create an account</h1>
      <p className="mt-2 text-sm leading-6 text-[#60716b]">New registrations are assigned the Resident role.</p>
      <form className="mt-8 space-y-5" onSubmit={handleSubmit}>
        <label className="block text-sm font-semibold" htmlFor="register-name">
          Full name
          <input className="mt-2 min-h-11 w-full border border-[#ccd8d1] bg-white px-3 outline-none focus:border-[#176f65] focus:ring-2 focus:ring-[#176f65]/20" id="register-name" name="full_name" type="text" autoComplete="name" maxLength={200} required value={form.full_name} onChange={updateField} />
        </label>
        <label className="block text-sm font-semibold" htmlFor="register-email">
          Email
          <input className="mt-2 min-h-11 w-full border border-[#ccd8d1] bg-white px-3 outline-none focus:border-[#176f65] focus:ring-2 focus:ring-[#176f65]/20" id="register-email" name="email" type="email" autoComplete="email" required value={form.email} onChange={updateField} />
        </label>
        <label className="block text-sm font-semibold" htmlFor="register-mobile">
          Mobile number
          <input className="mt-2 min-h-11 w-full border border-[#ccd8d1] bg-white px-3 outline-none focus:border-[#176f65] focus:ring-2 focus:ring-[#176f65]/20" id="register-mobile" name="mobile_number" type="tel" autoComplete="tel" minLength={7} maxLength={30} required value={form.mobile_number} onChange={updateField} />
        </label>
        <label className="block text-sm font-semibold" htmlFor="register-password">
          Password
          <input className="mt-2 min-h-11 w-full border border-[#ccd8d1] bg-white px-3 outline-none focus:border-[#176f65] focus:ring-2 focus:ring-[#176f65]/20" id="register-password" name="password" type="password" autoComplete="new-password" minLength={12} maxLength={128} required value={form.password} onChange={updateField} />
          <span className="mt-1 block text-xs font-normal text-[#71827b]">Use at least 12 characters.</span>
        </label>
        {error && <p className="text-sm text-[#a14639]" role="alert">{error}</p>}
        <button className="min-h-11 w-full bg-[#176f65] px-4 text-sm font-bold text-white hover:bg-[#10584f] disabled:cursor-wait disabled:opacity-60" disabled={isLoading} type="submit">
          {isLoading ? 'Creating account…' : 'Create Resident account'}
        </button>
      </form>
      <p className="mt-6 text-sm text-[#60716b]">Already registered? <Link className="font-bold text-[#176f65] underline underline-offset-4" to="/login">Log in</Link></p>
    </section>
  )
}

export default RegisterPage
