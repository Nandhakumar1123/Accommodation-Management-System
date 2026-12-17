import React from 'react'
import { Link } from 'react-router-dom'

function NotFoundPage() {
  return (
    <section className="max-w-xl">
      <p className="text-xs font-extrabold uppercase tracking-[0.18em] text-[#176f65]">404</p>
      <h1 className="mt-3 text-3xl font-semibold tracking-[-0.03em]">Page not found</h1>
      <Link className="mt-6 inline-block text-sm font-bold text-[#176f65] underline underline-offset-4" to="/">
        Return home
      </Link>
    </section>
  )
}

export default NotFoundPage