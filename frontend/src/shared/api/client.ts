import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios'

import type { AuthUser } from '@/shared/auth/roles'

/**
 * The access token lives only in memory. The refresh token is an httpOnly cookie
 * set by Django, so on a 401 we call /auth/refresh/ once and retry.
 */
let accessToken: string | null = null
let onSessionExpired: (() => void) | null = null

export function setAccessToken(token: string | null) {
  accessToken = token
}

export function setSessionExpiredHandler(handler: () => void) {
  onSessionExpired = handler
}

export const api = axios.create({
  baseURL: '/api/v1',
  withCredentials: true,
})

api.interceptors.request.use((config) => {
  if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`
  return config
})

export interface Session {
  access: string
  user: AuthUser
}

// Several requests can 401 at once; they all wait on the same refresh call.
let refreshing: Promise<Session> | null = null

const postRefresh = () => axios.post<Session>('/api/v1/auth/refresh/', null, { withCredentials: true })

/**
 * Renews the access token from the refresh cookie and returns it with the user.
 * If another tab renewed the same cookie a moment earlier, the server answers "rotated";
 * the browser then already holds the newer cookie, so one retry succeeds.
 */
export function refreshAccessToken(): Promise<Session> {
  refreshing ??= postRefresh()
    .catch(async (err: AxiosError<{ code?: string }>) => {
      if (err.response?.data?.code !== 'rotated') throw err
      await new Promise((r) => setTimeout(r, 300))
      return postRefresh()
    })
    .then((res) => {
      setAccessToken(res.data.access)
      return res.data
    })
    .finally(() => {
      refreshing = null
    })
  return refreshing
}

type RetryConfig = InternalAxiosRequestConfig & { _retried?: boolean }

api.interceptors.response.use(
  (res) => res,
  async (error: AxiosError) => {
    const original = error.config as RetryConfig | undefined
    const isAuthCall = original?.url?.startsWith('/auth/')
    if (error.response?.status !== 401 || !original || original._retried || isAuthCall) {
      throw error
    }
    original._retried = true
    try {
      await refreshAccessToken()
    } catch {
      setAccessToken(null)
      onSessionExpired?.()
      throw error
    }
    return api(original)
  },
)

/** 'invoice_date' → 'Invoice date'. */
const fieldLabel = (field: string) => (field.charAt(0).toUpperCase() + field.slice(1)).replaceAll('_', ' ')

/**
 * The first message in a DRF error, however deeply nested, with where it was found:
 * {"items": [{}, {"rate": ["…"]}]} → "Line 2 › Rate: …".
 */
function firstError(value: unknown, path: string[] = []): { path: string[]; message: string } | null {
  if (typeof value === 'string') return { path, message: value }
  if (Array.isArray(value)) {
    for (const [n, v] of value.entries()) {
      // A list of objects is a list of rows (e.g. invoice lines); a list of strings is messages.
      const found = firstError(v, v && typeof v === 'object' && !Array.isArray(v) ? [...path, `Line ${n + 1}`] : path)
      if (found) return found
    }
    return null
  }
  if (value && typeof value === 'object') {
    for (const [k, v] of Object.entries(value)) {
      const found = firstError(v, k === 'non_field_errors' || k === 'detail' ? path : [...path, fieldLabel(k)])
      if (found) return found
    }
  }
  return null
}

/** Turns a DRF error response into one readable message. */
export function apiErrorMessage(error: unknown, fallback = 'Something went wrong.'): string {
  if (!axios.isAxiosError(error)) return fallback
  const data = error.response?.data as unknown
  if (!data) return error.message || fallback
  if (typeof data === 'string') return error.response?.status && error.response.status >= 500 ? fallback : data.slice(0, 300)
  const found = firstError(data)
  if (!found) return fallback
  return found.path.length ? `${found.path.join(' › ')}: ${found.message}` : found.message
}
