import { useEffect, useState } from 'react'
import apiClient from '../services/apiClient.js'

const errorText = error => {
  const detail = error.response?.data?.detail
  return Array.isArray(detail) ? detail.map(item => item.msg).join(', ') : detail || 'Could not load occupancy analytics.'
}

function Metric({ label, value, detail }) {
  return (
    <article className="rounded-xl border border-slate-200 bg-white p-5">
      <p className="text-sm font-medium text-slate-500">{label}</p>
      <p className="mt-2 text-3xl font-bold text-slate-900">{value}</p>
      {detail && <p className="mt-1 text-xs text-slate-500">{detail}</p>}
    </article>
  )
}

function OccupancyChart({ title, points, series, description }) {
  const plotted = points.filter(point => point.occupancy_percentage !== null)
  if (plotted.length === 0) {
    return (
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="font-bold">{title}</h2>
        <p className="mt-4 text-sm text-slate-500">Occupancy cannot be calculated without registered bed capacity.</p>
        <ul className="mt-3 flex flex-wrap gap-3 text-xs text-slate-500">
          {points.map(point => <li key={point.month}>{point.month} · Unavailable</li>)}
        </ul>
      </section>
    )
  }

  const coordinates = plotted.map((point, index) => {
    const x = plotted.length === 1 ? 300 : 24 + (index * 552) / (plotted.length - 1)
    const y = 176 - (point.occupancy_percentage * 1.5)
    return { ...point, x, y }
  })

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5">
      <h2 className="font-bold">{title}</h2>
      <p className="mt-1 text-sm text-slate-500">{description}</p>
      <svg
        aria-label={title}
        className="mt-4 h-48 w-full overflow-visible"
        role="img"
        viewBox="0 0 600 200"
      >
        <line stroke="#cbd5e1" x1="20" x2="580" y1="176" y2="176" />
        <line stroke="#e2e8f0" x1="20" x2="580" y1="26" y2="26" />
        <polyline
          data-values={points.map(point => point.occupancy_percentage ?? '').join(',')}
          data-testid={`${series}-occupancy-line`}
          fill="none"
          points={coordinates.map(point => `${point.x},${point.y}`).join(' ')}
          stroke={series === 'forecast' ? '#d97706' : '#047857'}
          strokeDasharray={series === 'forecast' ? '7 5' : undefined}
          strokeWidth="3"
        />
        {coordinates.map(point => (
          <circle
            cx={point.x}
            cy={point.y}
            fill={series === 'forecast' ? '#d97706' : '#047857'}
            key={point.month}
            r="4"
          />
        ))}
      </svg>
      <ul className="mt-2 grid gap-2 text-xs text-slate-600 sm:grid-cols-3 lg:grid-cols-4">
        {points.map(point => (
          <li key={point.month}>
            <span className="font-semibold">{point.month}</span>
            {' · '}
            {point.occupancy_percentage === null
              ? 'Unavailable'
              : `${point.occupancy_percentage}% ${point.kind}`}
          </li>
        ))}
      </ul>
    </section>
  )
}

function PropertyComparison({ properties }) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5">
      <h2 className="font-bold">Property-wise occupancy comparison</h2>
      {properties.length === 0 ? (
        <p className="mt-4 text-sm text-slate-500">No active properties are available to compare.</p>
      ) : (
        <div className="mt-4 space-y-4">
          {properties.map(property => (
            <article key={property.building_id}>
              <div className="flex flex-wrap justify-between gap-2 text-sm">
                <h3 className="font-semibold">{property.building_name}</h3>
                <span>{property.occupancy_percentage}% · {property.occupied_beds}/{property.total_bed_capacity} beds</span>
              </div>
              <div
                aria-label={`${property.building_name} occupancy`}
                aria-valuemax="100"
                aria-valuemin="0"
                aria-valuenow={property.occupancy_percentage}
                className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100"
                role="meter"
              >
                <div
                  className="h-full rounded-full bg-emerald-700"
                  style={{ width: `${Math.min(property.occupancy_percentage, 100)}%` }}
                />
              </div>
              <p className="mt-1 text-xs text-slate-500">
                {property.available_beds} available · {property.unavailable_beds} unavailable
              </p>
            </article>
          ))}
        </div>
      )}
    </section>
  )
}

export default function OccupancyForecastingPage() {
  const [summary, setSummary] = useState(null)
  const [forecast, setForecast] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    Promise.all([
      apiClient.get('/occupancy/summary'),
      apiClient.get('/occupancy/forecast'),
    ])
      .then(([summaryResponse, forecastResponse]) => {
        if (!active) return
        setSummary(summaryResponse.data)
        setForecast(forecastResponse.data)
      })
      .catch(reason => {
        if (active) setError(errorText(reason))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [])

  if (loading) {
    return <p className="text-sm text-slate-500" role="status">Loading occupancy analytics…</p>
  }
  if (error) {
    return <p className="rounded-lg bg-red-50 p-4 text-sm text-red-800" role="alert">{error}</p>
  }
  if (!summary || !forecast) return null

  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs font-bold uppercase tracking-[.2em] text-emerald-700">Operations</p>
        <h1 className="mt-2 text-3xl font-bold">Occupancy forecasting</h1>
        <p className="mt-2 max-w-3xl text-slate-600">
          Current bed use, actual monthly history, and a transparent three-month moving-average forecast.
        </p>
      </header>

      {summary.total_bed_capacity === 0 && (
        <p className="rounded-lg border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-600">
          No active beds are registered yet. Occupancy percentages are zero and forecasts are unavailable until capacity exists.
        </p>
      )}

      <section aria-label="Occupancy summary" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Metric label="Total bed capacity" value={summary.total_bed_capacity} detail={`As of ${summary.as_of_date}`} />
        <Metric label="Occupied beds" value={summary.currently_occupied_beds} />
        <Metric label="Available beds" value={summary.available_beds} detail={`${summary.unavailable_beds} unavailable`} />
        <Metric label="Occupancy" value={`${summary.occupancy_percentage}%`} />
      </section>

      <section aria-label="Occupied and available bed breakdown" className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="font-bold">Available and occupied beds</h2>
        <div className="mt-4 flex h-4 overflow-hidden rounded-full bg-slate-100" role="img" aria-label={`${summary.currently_occupied_beds} occupied, ${summary.available_beds} available, ${summary.unavailable_beds} unavailable`}>
          {summary.total_bed_capacity > 0 && (
            <>
              <div className="bg-emerald-700" style={{ width: `${(summary.currently_occupied_beds / summary.total_bed_capacity) * 100}%` }} />
              <div className="bg-teal-300" style={{ width: `${(summary.available_beds / summary.total_bed_capacity) * 100}%` }} />
              <div className="bg-slate-300" style={{ width: `${(summary.unavailable_beds / summary.total_bed_capacity) * 100}%` }} />
            </>
          )}
        </div>
        <p className="mt-2 text-sm text-slate-600">
          {summary.currently_occupied_beds} occupied · {summary.available_beds} available · {summary.unavailable_beds} unavailable
        </p>
      </section>

      <OccupancyChart
        description={`Actual snapshots from ${forecast.history_start} through ${forecast.history_end}.`}
        points={forecast.historical}
        series="historical"
        title="Historical monthly occupancy"
      />
      <OccupancyChart
        description={forecast.forecast_method}
        points={forecast.forecast}
        series="forecast"
        title="Three-month occupancy forecast"
      />
      <PropertyComparison properties={forecast.property_comparisons} />
    </div>
  )
}
