import React from 'react'
import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth.js'
import UnauthorizedPage from '../pages/UnauthorizedPage.jsx'

function ProtectedRoute({ allowedRoles }) {
  const { user, isLoading } = useAuth()
  const location = useLocation()

  if (isLoading) return <p role="status" className="p-8 text-slate-500">Restoring your session...</p>
  if (!user) {
    return <Navigate to="/login" replace state={{ from: location }} />
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return <UnauthorizedPage />
  }

  return <Outlet />
}

export default ProtectedRoute

