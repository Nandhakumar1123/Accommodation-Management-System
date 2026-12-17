import { useState } from 'react'
import apiClient from '../services/apiClient.js'
import { useAuth } from '../hooks/useAuth.js'
import { USER_ROLES } from '../auth/roles.js'

const fieldClass = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm'
const examplesByRole = {
  staff: [
    'Create a building called North Tower with 10 floors',
    'Add a double room 305 with 2 beds to North House',
    'Generate monthly bills for North House',
    'Show unpaid employee bills',
    'Cancel Meena allocation',
    'View all building occupancy',
  ],
  resident: [
    'Find a bed under my budget of 3000',
    'Request a room transfer to North House',
    'Submit a maintenance complaint about a leaking tap',
    'View my monthly rent',
    'View my payment history',
    'Request allocation cancellation',
  ],
}

function getErrorMessage(error) {
  const detail = error.response?.data?.detail
  return Array.isArray(detail) ? detail.map(item => item.msg).join(', ') : detail || 'The operation could not be completed.'
}

function formatLabel(key) {
  return key.replaceAll('_', ' ').replace(/\b\w/g, character => character.toUpperCase())
}

function formatValue(value) {
  if (value === null || value === undefined || value === '') return '—'
  if (Array.isArray(value)) return value.map(formatValue).join(', ')
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

export default function AiOperationsPage() {
  const { user } = useAuth()
  const isResident = user?.role === USER_ROLES.RESIDENT
  const [query, setQuery] = useState('')
  const [pending, setPending] = useState(null)
  const [response, setResponse] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const examples = isResident ? examplesByRole.resident : examplesByRole.staff

  async function runOperation(command, confirmed = false) {
    setLoading(true)
    setError('')
    try {
      const { data } = await apiClient.post('/ai-operations/execute', {
        query: command.trim(),
        confirmed,
        page: 1,
        page_size: 20,
      })
      setResponse(data)
      setPending(data.status === 'confirmation_required' ? data : null)
    } catch (reason) {
      setResponse(null)
      setPending(null)
      setError(getErrorMessage(reason))
    } finally {
      setLoading(false)
    }
  }

  function submitCommand(event) {
    event?.preventDefault()
    if (!query.trim()) return
    runOperation(query)
  }

  function confirmOperation() {
    if (!pending) return
    setQuery(pending.original_query)
    runOperation(pending.original_query, true)
  }

  function cancelOperation() {
    setPending(null)
    setResponse(null)
  }

  const columns = response?.results?.length ? Object.keys(response.results[0]) : []

  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">AI Operations</p>
        <h1 className="mt-2 text-3xl font-bold">Do things with plain English</h1>
        <p className="mt-2 max-w-3xl text-slate-600">
          Ask the system to look up records or make changes. Read-only questions run immediately; important changes show a summary and ask for your confirmation first. Every action is checked against your role and building permissions.
        </p>
      </header>

      <form onSubmit={submitCommand} className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
        <label className="block space-y-1 text-sm font-semibold" htmlFor="ai-operation-query">
          What would you like to do?
          <input
            id="ai-operation-query"
            className={fieldClass}
            maxLength={500}
            minLength={3}
            placeholder={isResident ? 'e.g. View my monthly rent' : 'e.g. Show unpaid employee bills'}
            value={query}
            onChange={event => setQuery(event.target.value)}
            required
          />
        </label>
        <button
          className="rounded-lg bg-emerald-800 px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50"
          disabled={loading || query.trim().length < 3}
          type="submit"
        >
          {loading ? 'Working…' : 'Run command'}
        </button>
        <div>
          <h2 className="text-xs font-bold uppercase tracking-wide text-slate-500">Try an example</h2>
          <div className="mt-2 flex flex-wrap gap-2">
            {examples.map(example => (
              <button
                className="rounded-full border border-slate-300 px-3 py-1.5 text-left text-xs text-slate-700 hover:border-emerald-700 hover:text-emerald-800"
                key={example}
                onClick={() => setQuery(example)}
                type="button"
              >
                {example}
              </button>
            ))}
          </div>
        </div>
      </form>

      {loading && <p className="text-sm text-slate-500" role="status">Interpreting your command…</p>}
      {error && <p className="rounded-lg bg-red-50 p-3 text-sm text-red-800" role="alert">{error}</p>}

      {pending && (
        <section aria-label="Confirm operation" className="space-y-3 rounded-xl border border-amber-300 bg-amber-50 p-5">
          <h2 className="text-lg font-bold text-amber-900">Please confirm this change</h2>
          <p className="text-sm font-medium text-amber-900">{pending.summary}</p>
          <p className="text-sm text-amber-800">{pending.message}</p>
          {Object.keys(pending.parameters || {}).length > 0 && (
            <dl className="flex flex-wrap gap-x-5 gap-y-2 text-xs">
              {Object.entries(pending.parameters).map(([key, value]) => (
                <div key={key}>
                  <dt className="inline font-semibold">{formatLabel(key)}: </dt>
                  <dd className="inline text-amber-900">{formatValue(value)}</dd>
                </div>
              ))}
            </dl>
          )}
          <div className="flex gap-3">
            <button
              className="rounded-lg bg-emerald-800 px-5 py-2 text-sm font-semibold text-white disabled:opacity-50"
              disabled={loading}
              onClick={confirmOperation}
              type="button"
            >
              Confirm and run
            </button>
            <button
              className="rounded-lg border border-slate-300 px-5 py-2 text-sm font-semibold text-slate-700 disabled:opacity-50"
              disabled={loading}
              onClick={cancelOperation}
              type="button"
            >
              Cancel
            </button>
          </div>
        </section>
      )}

      {response && response.status !== 'confirmation_required' && (
        <section aria-label="Operation result" className="space-y-4">
          <div className={`rounded-xl border p-5 ${response.status === 'completed' ? 'border-emerald-200 bg-emerald-50' : 'border-slate-200 bg-white'}`}>
            <h2 className="text-lg font-bold">{response.status === 'completed' ? 'Done' : 'Not supported'}</h2>
            <p className="mt-2 text-sm font-medium text-slate-800">{response.summary || response.original_query}</p>
            <p className="mt-1 text-sm text-slate-700">{response.message}</p>
            <p className="mt-2 text-xs text-slate-500">Intent: {formatLabel(response.intent)}</p>
          </div>

          {response.result_count > 0 && (
            <>
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-xl font-bold">Results</h2>
                <p className="text-sm text-slate-600" aria-live="polite">
                  {response.result_count} result{response.result_count === 1 ? '' : 's'}
                </p>
              </div>
              {response.results.length === 0 ? (
                <p className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
                  No matching results.
                </p>
              ) : (
                <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
                  <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
                    <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
                      <tr>{columns.map(column => <th className="px-4 py-3" key={column}>{formatLabel(column)}</th>)}</tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {response.results.map((item, index) => (
                        <tr key={item.bed_id || item.charge_id || item.payment_id || item.request_id || item.building_id || `${index}`}>
                          {columns.map(column => (
                            <td className="whitespace-nowrap px-4 py-3 text-slate-700" key={column}>{formatValue(item[column])}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </section>
      )}
    </div>
  )
}
