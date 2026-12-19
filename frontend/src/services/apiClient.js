import axios from 'axios'

// Single Axios instance for every backend call.
//
// Security notes:
// - `withCredentials` is enabled so the session cookie is sent, and the backend
//   is the only place that decides who the caller is. The frontend never sends a
//   candidate id, and never claims to be authenticated.
// - No token is stored in localStorage, sessionStorage or a JS-readable cookie.
//   Authentication state lives in an HttpOnly cookie set by the backend.
// - Only VITE_API_BASE_URL is read from the environment. No secret, key or
//   credential is ever placed in the bundle.
const baseURL = import.meta.env.VITE_API_BASE_URL || ''

export const apiClient = axios.create({
  baseURL,
  withCredentials: true,
  timeout: 20000,
  headers: {
    Accept: 'application/json',
  },
})

// Normalise errors into a plain, display-safe shape. The backend returns a
// single error envelope; anything else is treated as an opaque failure so an
// unexpected upstream body is never rendered to the user.
apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const payload = error?.response?.data
    const envelope =
      payload && typeof payload === 'object' && typeof payload.code === 'string'
        ? {
            status: error.response.status,
            code: payload.code,
            message: payload.message || 'The request could not be completed.',
            details: Array.isArray(payload.details) ? payload.details : [],
            requestId: payload.request_id || null,
          }
        : {
            status: error?.response?.status ?? 0,
            code: 'network_error',
            message: 'The request could not be completed.',
            details: [],
            requestId: null,
          }
    return Promise.reject(envelope)
  },
)

export default apiClient
