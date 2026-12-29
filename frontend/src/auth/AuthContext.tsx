import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react'
import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { ShieldX } from 'lucide-react'
import { api } from '../api'
import type { AuthUser, LoginResponse, UserRole } from '../types'
import {
  AUTH_UNAUTHORIZED_EVENT,
  clearAccessToken,
  getAccessToken,
  setAccessToken,
} from './token'

export type AppPermission =
  | 'TEAM_VIEW'
  | 'USER_VIEW'
  | 'USER_MANAGE'
  | 'INQUIRY_ASSIGN'
  | 'REPLY_APPROVE'
  | 'PRODUCT_MANAGE'
  | 'KNOWLEDGE_MANAGE'
  | 'SYSTEM_CONFIG'
  | 'AUDIT_VIEW'

const allPermissions: AppPermission[] = [
  'TEAM_VIEW',
  'USER_VIEW',
  'USER_MANAGE',
  'INQUIRY_ASSIGN',
  'REPLY_APPROVE',
  'PRODUCT_MANAGE',
  'KNOWLEDGE_MANAGE',
  'SYSTEM_CONFIG',
  'AUDIT_VIEW',
]

const rolePermissions: Record<UserRole, ReadonlySet<AppPermission>> = {
  ADMIN: new Set(allPermissions),
  SALES_MANAGER: new Set([
    'TEAM_VIEW',
    'USER_VIEW',
    'INQUIRY_ASSIGN',
    'REPLY_APPROVE',
  ]),
  SALES: new Set(),
}

type AuthState = 'loading' | 'authenticated' | 'anonymous'

interface BootstrapPayload {
    setup_code?: string
    workspace_name?: string
  username: string
  password: string
  display_name: string
  email: string
}

interface AuthContextValue {
  state: AuthState
  user: AuthUser | null
  login: (username: string, password: string) => Promise<AuthUser>
  bootstrap: (payload: BootstrapPayload) => Promise<AuthUser>
  logout: () => Promise<void>
  refreshUser: () => Promise<AuthUser | null>
  hasRole: (...roles: UserRole[]) => boolean
  hasPermission: (permission: AppPermission) => boolean
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>('loading')
  const [user, setUser] = useState<AuthUser | null>(null)

  const establishSession = useCallback((result: LoginResponse): AuthUser => {
    setAccessToken(result.access_token)
    setUser(result.user)
    setState('authenticated')
    return result.user
  }, [])

  const clearSession = useCallback(() => {
    clearAccessToken()
    setUser(null)
    setState('anonymous')
  }, [])

  const refreshUser = useCallback(async (): Promise<AuthUser | null> => {
    if (!getAccessToken()) {
      clearSession()
      return null
    }

    try {
      const currentUser = await api.me()
      if (currentUser.status !== 'ACTIVE') {
        clearSession()
        return null
      }
      setUser(currentUser)
      setState('authenticated')
      return currentUser
    } catch {
      clearSession()
      return null
    }
  }, [clearSession])

  useEffect(() => {
    let active = true

    const initialize = async () => {
      if (!getAccessToken()) {
        if (active) setState('anonymous')
        return
      }

      try {
        const currentUser = await api.me()
        if (!active) return
        if (currentUser.status !== 'ACTIVE') {
          clearSession()
          return
        }
        setUser(currentUser)
        setState('authenticated')
      } catch {
        if (active) clearSession()
      }
    }

    const handleUnauthorized = () => {
      if (active) clearSession()
    }

    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, handleUnauthorized)
    void initialize()

    return () => {
      active = false
      window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, handleUnauthorized)
    }
  }, [clearSession])

  const login = useCallback(async (username: string, password: string) => {
    return establishSession(await api.login(username, password))
  }, [establishSession])

  const bootstrap = useCallback(async (payload: BootstrapPayload) => {
    return establishSession(await api.bootstrapAuth(payload))
  }, [establishSession])

  const logout = useCallback(async () => {
    try {
      if (getAccessToken()) await api.logout()
    } catch {
      // Local sign-out must still complete when the API is temporarily unavailable.
    } finally {
      clearSession()
    }
  }, [clearSession])

  const hasRole = useCallback((...roles: UserRole[]) => (
    Boolean(user && roles.includes(user.role))
  ), [user])

  const hasPermission = useCallback((permission: AppPermission) => (
    Boolean(user && rolePermissions[user.role].has(permission))
  ), [user])

  const value = useMemo<AuthContextValue>(() => ({
    state,
    user,
    login,
    bootstrap,
    logout,
    refreshUser,
    hasRole,
    hasPermission,
  }), [
    state,
    user,
    login,
    bootstrap,
    logout,
    refreshUser,
    hasRole,
    hasPermission,
  ])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside AuthProvider')
  return context
}

export function ProtectedRoute({
  children,
  roles,
  permission,
}: {
  children: ReactNode
  roles?: UserRole[]
  permission?: AppPermission
}) {
  const location = useLocation()
  const { state, user, hasPermission } = useAuth()

  if (state === 'loading') return <AuthLoading />
  if (state !== 'authenticated' || !user) {
    return <Navigate to="/login" replace state={{ from: location }} />
  }

  const roleAllowed = !roles || roles.includes(user.role)
  const permissionAllowed = !permission || hasPermission(permission)
  if (!roleAllowed || !permissionAllowed) return <Forbidden />

  return <>{children}</>
}

export function PermissionGate({
  permission,
  children,
  fallback = null,
}: {
  permission: AppPermission
  children: ReactNode
  fallback?: ReactNode
}) {
  const { hasPermission } = useAuth()
  return hasPermission(permission) ? <>{children}</> : <>{fallback}</>
}

function AuthLoading() {
  return (
    <div className="grid min-h-screen place-items-center bg-canvas text-slate-500">
      <div className="text-center">
        <span className="mx-auto block h-9 w-9 animate-spin rounded-full border-4 border-brand-100 border-t-brand-600" />
        <p className="mt-4 text-sm">正在验证企业会话…</p>
      </div>
    </div>
  )
}

function Forbidden() {
  return (
    <div className="card mx-auto mt-16 max-w-lg p-8 text-center">
      <ShieldX className="mx-auto text-amber-500" size={42} />
      <h1 className="mt-4 text-xl font-semibold text-slate-800">无权访问此页面</h1>
      <p className="mt-2 text-sm leading-6 text-slate-500">
        当前账号没有所需权限。如需处理团队或系统配置，请联系管理员。
      </p>
    </div>
  )
}
