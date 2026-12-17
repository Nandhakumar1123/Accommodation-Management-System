import React, { useEffect, useState } from 'react'
import AuthContext from './authContext.js'
import * as authService from '../services/authService.js'

function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [isLoading, setIsLoading] = useState(Boolean(authService.hasAccessToken?.()))

  useEffect(() => {
    let active = true
    function onExpired() { if (active) { setUser(null); setIsLoading(false) } }
    window.addEventListener('ams:session-expired', onExpired)
    if (authService.hasAccessToken()) {
      setIsLoading(true)
      authService.getCurrentUser()
        .then(currentUser => { if (active) setUser(currentUser) })
        .catch(() => { if (active) { authService.logout(); setUser(null) } })
        .finally(() => { if (active) setIsLoading(false) })
    }
    return () => { active = false; window.removeEventListener('ams:session-expired', onExpired) }
  }, [])

  async function login(credentials) {
    setIsLoading(true)
    try {
      const response = await authService.login(credentials)
      setUser(response.user)
      return response.user
    } finally {
      setIsLoading(false)
    }
  }

  async function register(details) {
    setIsLoading(true)
    try {
      return await authService.register(details)
    } finally {
      setIsLoading(false)
    }
  }

  function logout() {
    authService.logout()
    setUser(null)
  }

  return (
    <AuthContext.Provider value={{ user, isLoading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export { AuthProvider }
