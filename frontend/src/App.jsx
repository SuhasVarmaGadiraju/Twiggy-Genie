import { useEffect, useState } from 'react'
import { API_BASE_URL, fetchHealth } from './lib/api'

export default function App() {
  const [health, setHealth] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)

  const checkBackend = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await fetchHealth()
      setHealth(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reach backend')
      setHealth(null)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    checkBackend()
  }, [])

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto max-w-5xl px-6 py-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-orange-600 text-white font-bold">
              TG
            </span>
            <div>
              <h1 className="text-lg font-semibold tracking-tight">Twiggy Genie</h1>
              <p className="text-xs text-slate-500">AI Food Discovery &amp; Ordering</p>
            </div>
          </div>
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-600">
            API: {API_BASE_URL}
          </span>
        </div>
      </header>

      <main className="flex-1 mx-auto w-full max-w-5xl px-6 py-10">
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold">System Health</h2>
              <p className="text-sm text-slate-500 mt-1">
                Verifying connectivity between React frontend and FastAPI backend.
              </p>
            </div>
            <button
              type="button"
              onClick={checkBackend}
              disabled={loading}
              className="rounded-lg bg-orange-600 px-4 py-2 text-sm font-medium text-white hover:bg-orange-700 disabled:opacity-50 cursor-pointer"
            >
              {loading ? 'Checking...' : 'Re-check'}
            </button>
          </div>

          <div className="mt-5 rounded-lg border border-slate-100 bg-slate-50 p-4 text-sm">
            {loading && <p className="text-slate-600">Connecting to /api/health...</p>}
            {error && (
              <p className="text-red-600 font-medium">
                Backend unreachable: {error}
              </p>
            )}
            {!loading && health && (
              <dl className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div>
                  <dt className="text-xs uppercase tracking-wide text-slate-500">Status</dt>
                  <dd className="mt-1 font-semibold text-emerald-600">{health.status}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-slate-500">Service</dt>
                  <dd className="mt-1 font-medium text-slate-900">{health.service}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-slate-500">Environment</dt>
                  <dd className="mt-1 font-medium text-slate-900">{health.environment}</dd>
                </div>
              </dl>
            )}
          </div>
        </section>
      </main>
    </div>
  )
}
