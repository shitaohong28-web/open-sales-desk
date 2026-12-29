const ACCESS_TOKEN_KEY = 'open-sales-desk.access-token'
const LEGACY_CURRENT_USER_KEY = 'open-sales-desk.current-user-id'

export const AUTH_UNAUTHORIZED_EVENT = 'open-sales-desk:unauthorized'

let memoryToken: string | null = null

export function getAccessToken(): string | null {
  if (memoryToken) return memoryToken
  if (typeof window === 'undefined') return null

  try {
    memoryToken = window.sessionStorage.getItem(ACCESS_TOKEN_KEY)
  } catch {
    memoryToken = null
  }
  return memoryToken
}

export function setAccessToken(token: string): void {
  memoryToken = token
  if (typeof window === 'undefined') return

  try {
    window.sessionStorage.setItem(ACCESS_TOKEN_KEY, token)
    window.localStorage.removeItem(LEGACY_CURRENT_USER_KEY)
  } catch {
    // The in-memory token still supports the current tab when storage is blocked.
  }
}

export function clearAccessToken(): void {
  memoryToken = null
  if (typeof window === 'undefined') return

  try {
    window.sessionStorage.removeItem(ACCESS_TOKEN_KEY)
    window.localStorage.removeItem(LEGACY_CURRENT_USER_KEY)
  } catch {
    // Storage can be unavailable in hardened browser environments.
  }
}

export function notifyUnauthorized(): void {
  if (typeof window === 'undefined') return
  window.dispatchEvent(new Event(AUTH_UNAUTHORIZED_EVENT))
}
