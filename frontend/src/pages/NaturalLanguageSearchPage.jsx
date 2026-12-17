import { useState } from 'react'
import apiClient from '../services/apiClient.js'

const fieldClass = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm'
const examples = [
  'Show available beds in North House under 8000',
  'Find vacant single-sharing rooms',
  'Which buildings have the highest occupancy?',
  'Show residents with active allocations',
  'Find residents with pending maintenance requests',
  'Show overdue rent payments',
]

function getErrorMessage(error) {
  const detail = error.response?.data?.detail
  return Array.isArray(detail) ? detail.map(item => item.msg).join(', ') : detail || 'Search could not be completed.'
}

function formatLabel(key) {
  return key.replaceAll('_', ' ').replace(/\b\w/g, character => character.toUpperCase())
}

function formatValue(value) {
  if (value === null || value === undefined || value === '') return '—'
  if (Array.isArray(value)) return value.join(', ')
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

export default function NaturalLanguageSearchPage() {
  const [query, setQuery] = useState('')
  const [response, setResponse] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function submitSearch(event, page = 1) {
    event?.preventDefault()
    if (!query.trim()) return
    setLoading(true)
    setError('')
    try {
      const { data } = await apiClient.post('/search/natural-language', {
        query: query.trim(),
        page,
        page_size: 20,
      })
      setResponse(data)
    } catch (reason) {
      setResponse(null)
      setError(getErrorMessage(reason))
    } finally {
      setLoading(false)
    }
  }

  const activeFilters = response
    ? Object.entries(response.filters).filter(([, value]) => value !== null && value !== false)
    : []
  const columns = response?.results?.length ? Object.keys(response.results[0]) : []

  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">New AI</p>
        <h1 className="mt-2 text-3xl font-bold">AI search</h1>
        <p className="mt-2 max-w-3xl text-slate-600">
          Ask in plain English about beds, residents, maintenance, and billing. The new AI turns your question into safe filters and only returns records you are allowed to see.
        </p>
      </header>

      <form onSubmit={submitSearch} className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
        <label className="block space-y-1 text-sm font-semibold" htmlFor="natural-search-query">
          What would you like to find?
          <input
            id="natural-search-query"
            className={fieldClass}
            maxLength={500}
            minLength={3}
            placeholder="e.g. Show available beds in North House under 8000"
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
          {loading ? 'Searching…' : 'Search'}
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

      {loading && <p className="text-sm text-slate-500" role="status">Interpreting your query and searching authorized records…</p>}
      {error && <p className="rounded-lg bg-red-50 p-3 text-sm text-red-800" role="alert">{error}</p>}

      {response && (
        <section aria-label="Natural language search results" className="space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-5">
            <h2 className="text-lg font-bold">Interpreted query</h2>
            <p className="mt-2 text-sm font-medium text-slate-800">{response.original_query}</p>
            <p className="mt-1 text-sm text-slate-700">{response.explanation}</p>
            <p className="mt-2 text-xs text-slate-500">Intent: {formatLabel(response.intent)}</p>
            {activeFilters.length > 0 && (
              <dl className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-xs">
                {activeFilters.map(([key, value]) => (
                  <div key={key}>
                    <dt className="inline font-semibold">{formatLabel(key)}: </dt>
                    <dd className="inline text-slate-600">{formatValue(value)}</dd>
                  </div>
                ))}
              </dl>
            )}
          </div>

          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-xl font-bold">Results</h2>
            <p className="text-sm text-slate-600" aria-live="polite">
              {response.result_count} result{response.result_count === 1 ? '' : 's'}
            </p>
          </div>

          {response.results.length === 0 ? (
            <p className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
              No matching results. Try a different query or one of the examples above.
            </p>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
              <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
                  <tr>{columns.map(column => <th className="px-4 py-3" key={column}>{formatLabel(column)}</th>)}</tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {response.results.map((item, index) => (
                    <tr key={item.bed_id || item.allocation_id || item.request_id || item.charge_id || item.payment_id || `${index}`}>
                      {columns.map(column => (
                        <td className="whitespace-nowrap px-4 py-3 text-slate-700" key={column}>{formatValue(item[column])}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {response.pages > 1 && (
            <nav aria-label="Search result pages" className="flex items-center justify-center gap-3">
              <button
                className="rounded border border-slate-300 px-3 py-1.5 text-sm disabled:opacity-50"
                disabled={loading || response.page <= 1}
                onClick={() => submitSearch(null, response.page - 1)}
                type="button"
              >
                Previous
              </button>
              <span className="text-sm text-slate-600">Page {response.page} of {response.pages}</span>
              <button
                className="rounded border border-slate-300 px-3 py-1.5 text-sm disabled:opacity-50"
                disabled={loading || response.page >= response.pages}
                onClick={() => submitSearch(null, response.page + 1)}
                type="button"
              >
                Next
              </button>
            </nav>
          )}
        </section>
      )}
    </div>
  )
}
