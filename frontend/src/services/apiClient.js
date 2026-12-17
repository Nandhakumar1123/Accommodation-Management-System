import axios from 'axios'
import { getAccessToken } from './authToken.js'
import { clearAccessToken } from './authToken.js'

const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api',
  timeout: 5000,
})

apiClient.interceptors.request.use((config) => {
  const token = getAccessToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

apiClient.interceptors.response.use(
  response => response,
  error => {
    const inactive = error.response?.status === 403 && error.response?.data?.detail === 'User account is inactive'
    if (error.response?.status === 401 || inactive) {
      clearAccessToken()
      if (typeof window !== 'undefined') window.dispatchEvent(new Event('ams:session-expired'))
    }
    return Promise.reject(error)
  },
)

export default apiClient
