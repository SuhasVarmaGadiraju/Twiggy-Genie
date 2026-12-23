import { CheckCircle2, Loader2, Menu } from 'lucide-react'
import { useEffect, useState } from 'react'
import ErrorBanner from '../components/common/ErrorBanner'
import Sidebar from '../components/layout/Sidebar'
import { useAuth } from '../hooks/useAuth'
import { getCart, updateProfile } from '../lib/api'
import { ALLERGEN_OPTIONS, CITIES, DIET_OPTIONS } from '../lib/constants'

export default function Profile() {
  const { user, profile, refreshProfile, logout } = useAuth()
  const [navOpen, setNavOpen] = useState(false)

  const [city, setCity] = useState(profile?.city || 'Bengaluru')
  const [address, setAddress] = useState(profile?.address || '')
  const [diet, setDiet] = useState(profile?.diet || 'veg')
  const [allergens, setAllergens] = useState(profile?.allergens || [])
  const [budget, setBudget] = useState(
    profile?.budget != null ? String(profile.budget) : '',
  )
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [savedNotice, setSavedNotice] = useState('')
  const [cartWarning, setCartWarning] = useState('')

  useEffect(() => {
    if (!profile) return
    setCity(profile.city || 'Bengaluru')
    setAddress(profile.address || '')
    setDiet(profile.diet || 'veg')
    setAllergens(profile.allergens || [])
    setBudget(profile.budget != null ? String(profile.budget) : '')
  }, [profile])

  const toggleAllergen = (value) => {
    setAllergens((prev) =>
      prev.includes(value) ? prev.filter((item) => item !== value) : [...prev, value],
    )
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setSavedNotice('')
    setCartWarning('')

    if (address.trim() && address.trim().length < 3) {
      setError('Delivery address must be at least 3 characters.')
      return
    }
    const parsedBudget = budget.trim() ? Number(budget.trim()) : null
    if (parsedBudget !== null && (!Number.isInteger(parsedBudget) || parsedBudget <= 0)) {
      setError('Default budget must be a positive whole number in INR.')
      return
    }

    setSaving(true)
    try {
      await updateProfile({
        city,
        address: address.trim() || null,
        diet,
        allergens,
        budget: parsedBudget,
      })
      await refreshProfile()
      const updatedCart = await getCart()
      if (updatedCart?.validation_errors?.length > 0) {
        setCartWarning(
          updatedCart.validation_errors.map((issue) => issue.message).join(' '),
        )
      }
      setSavedNotice('Profile and safety guardrails updated.')
    } catch (err) {
      setError(err.message || 'Could not update profile.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-[#FAF7F2] lg:flex-row">
      <div className="flex items-center justify-between border-b border-[#E7E0D6] bg-white px-4 py-3 lg:hidden">
        <button
          type="button"
          onClick={() => setNavOpen(true)}
          aria-label="Open navigation"
          className="rounded-lg p-1.5 text-stone-700 hover:bg-stone-100"
        >
          <Menu className="h-5 w-5" />
        </button>
        <span className="text-sm font-semibold text-stone-900">Profile &amp; Guardrails</span>
        <div className="w-8" />
      </div>

      <Sidebar
        user={user}
        profile={profile}
        onLogout={logout}
        open={navOpen}
        onClose={() => setNavOpen(false)}
      />

      <main className="flex-1 px-4 py-8 sm:px-8">
        <div className="mx-auto max-w-2xl rounded-2xl border border-[#E7E0D6] bg-white p-6 sm:p-8">
          <div className="border-b border-[#E7E0D6] pb-4">
            <h1 className="text-lg font-semibold text-stone-900">
              Profile &amp; Safety Guardrails
            </h1>
            <p className="mt-1 text-xs text-stone-500">
              {user?.name} ({user?.email}) — Changes take effect immediately for Genie
              recommendations and cart checks.
            </p>
          </div>

          <div className="mt-4 space-y-3">
            <ErrorBanner message={error} onDismiss={() => setError('')} />
            {savedNotice && (
              <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                <span>{savedNotice}</span>
              </div>
            )}
            {cartWarning && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
                Active cart conflict: {cartWarning}
              </div>
            )}
          </div>

          <form onSubmit={handleSubmit} className="mt-6 space-y-5" noValidate>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="prof-city" className="block text-xs font-medium text-stone-700">
                  City
                </label>
                <select
                  id="prof-city"
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-[#E7E0D6] bg-[#FAF7F2] px-3.5 py-2.5 text-sm text-stone-900 focus:border-orange-500 focus:bg-white focus:outline-none"
                >
                  {CITIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="prof-budget" className="block text-xs font-medium text-stone-700">
                  Default budget (INR)
                </label>
                <input
                  id="prof-budget"
                  type="number"
                  min="1"
                  step="1"
                  value={budget}
                  onChange={(e) => setBudget(e.target.value)}
                  placeholder="No cap"
                  className="mt-1 w-full rounded-xl border border-[#E7E0D6] bg-[#FAF7F2] px-3.5 py-2.5 text-sm text-stone-900 focus:border-orange-500 focus:bg-white focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label htmlFor="prof-address" className="block text-xs font-medium text-stone-700">
                Delivery address
              </label>
              <input
                id="prof-address"
                type="text"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder="Enter your delivery address"
                className="mt-1 w-full rounded-xl border border-[#E7E0D6] bg-[#FAF7F2] px-3.5 py-2.5 text-sm text-stone-900 focus:border-orange-500 focus:bg-white focus:outline-none"
              />
            </div>

            <fieldset>
              <legend className="text-xs font-medium text-stone-700">
                Dietary preference
              </legend>
              <div className="mt-2 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                {DIET_OPTIONS.map((opt) => (
                  <label
                    key={opt.value}
                    className={`flex cursor-pointer items-center justify-center rounded-xl border px-3 py-2.5 text-xs font-medium transition ${
                      diet === opt.value
                        ? 'border-orange-600 bg-orange-50 text-orange-800'
                        : 'border-[#E7E0D6] bg-[#FAF7F2] text-stone-700 hover:bg-stone-100'
                    }`}
                  >
                    <input
                      type="radio"
                      name="profile-diet"
                      value={opt.value}
                      checked={diet === opt.value}
                      onChange={() => setDiet(opt.value)}
                      className="sr-only"
                    />
                    {opt.label}
                  </label>
                ))}
              </div>
            </fieldset>

            <fieldset>
              <legend className="text-xs font-medium text-stone-700">
                Allergens to avoid
              </legend>
              <div className="mt-2 flex flex-wrap gap-2">
                {ALLERGEN_OPTIONS.map((opt) => {
                  const selected = allergens.includes(opt.value)
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => toggleAllergen(opt.value)}
                      className={`rounded-full border px-3.5 py-1.5 text-xs font-medium transition ${
                        selected
                          ? 'border-orange-600 bg-orange-600 text-white'
                          : 'border-[#E7E0D6] bg-[#FAF7F2] text-stone-700 hover:bg-stone-100'
                      }`}
                    >
                      {opt.label}
                    </button>
                  )
                })}
              </div>
            </fieldset>

            <div className="flex justify-end pt-2">
              <button
                type="submit"
                disabled={saving}
                className="flex items-center gap-2 rounded-xl bg-orange-600 px-5 py-2.5 text-sm font-medium text-white transition hover:bg-orange-700 disabled:opacity-60"
              >
                {saving && <Loader2 className="h-4 w-4 animate-spin" />}
                {saving ? 'Saving...' : 'Save preferences'}
              </button>
            </div>
          </form>
        </div>
      </main>
    </div>
  )
}
