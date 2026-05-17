// AuthContext: holds the in-memory AuthSession + wires the API client's
// token-getter and unauthorized callback. Schedules a background refresh
// ~5 minutes before the id_token expires so an active session never lapses
// while the user is mid-flow.

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import {
  passwordAuth,
  refreshAuth,
  signUp as cognitoSignUp,
  confirmSignUp as cognitoConfirmSignUp,
  resendConfirmationCode as cognitoResend,
} from './cognito'
import type { AuthSession } from './types'
import { setAuthTokenGetter, setOnUnauthorized } from '../api/client'

interface AuthContextValue {
  session: AuthSession | null
  signIn: (email: string, password: string) => Promise<void>
  signUp: (email: string, password: string) => Promise<void>
  confirm: (email: string, code: string) => Promise<void>
  resend: (email: string) => Promise<void>
  signOut: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

// Refresh this many ms before the token's `exp` to give the network a buffer.
const REFRESH_LEAD_MS = 5 * 60 * 1000

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<AuthSession | null>(null)
  const sessionRef = useRef<AuthSession | null>(null)
  sessionRef.current = session

  const signOut = useCallback(() => {
    setSession(null)
  }, [])

  // Wire the API client's token-getter once. Re-reads sessionRef on every call
  // so it always sees the latest token without re-registering.
  useEffect(() => {
    setAuthTokenGetter(() => sessionRef.current?.idToken ?? null)
    setOnUnauthorized(() => {
      // Token rejected by the API. Drop the session so the FE routes to login.
      setSession(null)
    })
    return () => {
      setAuthTokenGetter(null)
      setOnUnauthorized(null)
    }
  }, [])

  // Schedule a refresh whenever the session changes.
  useEffect(() => {
    if (!session) return
    const now = Date.now()
    const fireAt = session.expiresAt - REFRESH_LEAD_MS
    const delay = Math.max(0, fireAt - now)

    const timer = window.setTimeout(async () => {
      if (!sessionRef.current) return
      try {
        const refreshed = await refreshAuth(sessionRef.current.refreshToken)
        setSession({
          user: refreshed.user,
          idToken: refreshed.idToken,
          accessToken: refreshed.accessToken,
          refreshToken: sessionRef.current.refreshToken,
          expiresAt: refreshed.expiresAt,
        })
      } catch {
        // Refresh failed (token revoked, network down, pool deleted). Drop the
        // session and let the user re-authenticate.
        setSession(null)
      }
    }, delay)

    return () => window.clearTimeout(timer)
  }, [session])

  const signIn = useCallback(async (email: string, password: string) => {
    const next = await passwordAuth(email, password)
    setSession(next)
  }, [])

  const signUp = useCallback(async (email: string, password: string) => {
    await cognitoSignUp(email, password)
  }, [])

  const confirm = useCallback(async (email: string, code: string) => {
    await cognitoConfirmSignUp(email, code)
  }, [])

  const resend = useCallback(async (email: string) => {
    await cognitoResend(email)
  }, [])

  const value: AuthContextValue = {
    session,
    signIn,
    signUp,
    confirm,
    resend,
    signOut,
  }

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
