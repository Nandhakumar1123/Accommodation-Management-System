const TOKEN_KEY = 'ams_access_token'
const RETIRED_TOKEN_KEY = 'nectar_access_token'

function readStoredToken() {
  if (typeof window === 'undefined') return null
  const current = window.sessionStorage.getItem(TOKEN_KEY)
  const retired = window.sessionStorage.getItem(RETIRED_TOKEN_KEY)
  if (retired) window.sessionStorage.removeItem(RETIRED_TOKEN_KEY)
  if (current) return current
  if (retired) window.sessionStorage.setItem(TOKEN_KEY, retired)
  return retired
}

let accessToken = readStoredToken()

export function getAccessToken() {
  return accessToken
}

export function setAccessToken(token) {
  accessToken = token
  if (typeof window !== 'undefined') window.sessionStorage.setItem(TOKEN_KEY, token)
}

export function clearAccessToken() {
  accessToken = null
  if (typeof window !== 'undefined') {
    window.sessionStorage.removeItem(TOKEN_KEY)
    window.sessionStorage.removeItem(RETIRED_TOKEN_KEY)
  }
}
