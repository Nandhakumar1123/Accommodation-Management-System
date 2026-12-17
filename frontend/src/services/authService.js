import apiClient from './apiClient.js'
import { clearAccessToken, getAccessToken, setAccessToken } from './authToken.js'

export async function register(payload) {
  const response = await apiClient.post('/auth/register', payload)
  return response.data
}

export async function login(payload) {
  const response = await apiClient.post('/auth/login', payload)
  setAccessToken(response.data.access_token)
  return response.data
}

export async function getCurrentUser() {
  const response = await apiClient.get('/auth/me')
  return response.data
}

export async function changePassword(payload) {
  const response = await apiClient.post('/auth/change-password', payload)
  return response.data
}

export function logout() {
  clearAccessToken()
}

export function hasAccessToken() {
  return Boolean(getAccessToken())
}
