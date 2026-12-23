import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'

export default function ProtectedRoute({ children }) {
  const { isAuthenticated, loading } = useAuth()
  const location = useLocation()

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#FAF7F2]">
        <div className="flex items-center gap-3 rounded-xl border border-[#E7E0D6] bg-white px-5 py-3 text-sm text-stone-600 shadow-xs">
          <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-orange-500" />
          Restoring your Twiggy Genie session...
        </div>
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }

  return children
}
