import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import {
  clearToken,
  fetchMe,
  login as apiLogin,
  signup as apiSignup,
  setToken,
  updateProfile as apiUpdateProfile,
} from '../api/client'
import type { UserOut } from '../api/types'
import { AuthContext } from '../hooks/useAuth'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserOut | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    fetchMe()
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setIsLoading(false))
  }, [])

  const login = async (email: string, password: string) => {
    const result = await apiLogin({ email, password })
    setToken(result.access_token)
    setUser(result.user)
  }

  const signup = async (fullName: string, email: string, password: string) => {
    const result = await apiSignup({ full_name: fullName, email, password })
    setToken(result.access_token)
    setUser(result.user)
  }

  const updateProfile = async (fullName: string) => {
    const result = await apiUpdateProfile({ full_name: fullName })
    setUser(result)
  }

  const logout = () => {
    clearToken()
    setUser(null)
  }

  return (
    <AuthContext.Provider value={{ user, isLoading, login, signup, updateProfile, logout }}>
      {children}
    </AuthContext.Provider>
  )
}
