import { useEffect, useState } from 'react'
import { getHealth } from '../services/healthService.js'

function useBackendHealth() {
  const [health, setHealth] = useState({ state: 'loading', message: '' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true

    getHealth()
      .then(() => {
        if (active) setHealth({ state: 'healthy', message: '' })
      })
      .catch(() => {
        if (active) {
          setHealth({
            state: 'error',
            message: 'Could not reach the API. Confirm the backend is running, then retry.',
          })
        }
      })

    return () => {
      active = false
    }
  }, [attempt])

  function retry() {
    setHealth({ state: 'loading', message: '' })
    setAttempt((current) => current + 1)
  }

  return { health, retry }
}

export { useBackendHealth }