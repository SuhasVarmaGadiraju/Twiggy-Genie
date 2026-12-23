import { createContext, useCallback, useEffect, useState } from 'react'
import {
  getMe,
  getProfile,
  getStoredToken,
  loginUser,
  registerUser,
  setStoredToken,
  setUnauthorizedHandler,
} from '../lib/api'

export const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [profile, setProfile] = useState(null)
  const [loading, setLoading] = useState(true)

  const logout = useCallback(() => {
    setStoredToken(null)
    setUser(null)
    setProfile(null)
  }, [])

  const refreshProfile = useCallback(async () => {
    const prof = await getProfile()
    setProfile(prof)
    return prof
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(logout)
    return () => setUnauthorizedHandler(null)
  }, [logout])

  useEffect(() => {
    let active = true
    async function restoreSession() {
      const token = getStoredToken()
      if (!token) {
        if (active) setLoading(false)
        return
      }
      try {
        const [me, prof] = await Promise.all([getMe(), getProfile()])
        if (active) {
          setUser(me)
          setProfile(prof)
        }
      } catch {
        setStoredToken(null)
        if (active) {
          setUser(null)
          setProfile(null)
        }
      } finally {
        if (active) setLoading(false)
      }
    }
    restoreSession()
    return () => {
      active = false
    }
  }, [])

  const login = useCallback(async (credentials) => {
    const res = await loginUser(credentials)
    setStoredToken(res.access_token)
    setUser(res.user)
    const prof = await getProfile()
    setProfile(prof)
    return res.user
  }, [])

  const register = useCallback(async (payload) => {
    const res = await registerUser(payload)
    setStoredToken(res.access_token)
    setUser(res.user)
    const prof = await getProfile()
    setProfile(prof)
    return res.user
  }, [])

  return (
    <AuthContext.Provider
      value={{
        user,
        profile,
        loading,
        isAuthenticated: Boolean(user),
        login,
        register,
        logout,
        refreshProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}
