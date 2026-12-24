import { streamSseRequest } from './sse'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ??
  (import.meta.env.PROD ? '' : 'http://127.0.0.1:8000')

const TOKEN_STORAGE_KEY = 'twiggy_genie_token'

let unauthorizedHandler = null

export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = fn
}

export function getStoredToken() {
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

export function setStoredToken(token) {
  try {
    if (token) {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token)
    } else {
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY)
    }
  } catch {
    // Ignore storage failures in restricted contexts
  }
}

export class ApiError extends Error {
  constructor(message, { code = 'API_ERROR', status = 500, details = {} } = {}) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.details = details
  }
}

async function apiRequest(path, { method = 'GET', body, auth = true, signal } = {}) {
  const headers = {}
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }
  if (auth) {
    const token = getStoredToken()
    if (token) {
      headers.Authorization = `Bearer ${token}`
    }
  }

  let response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    })
  } catch {
    throw new ApiError('Unable to reach Twiggy Genie server. Please check your connection.', {
      code: 'NETWORK_ERROR',
      status: 0,
    })
  }

  if (response.status === 401 && auth) {
    setStoredToken(null)
    if (unauthorizedHandler) unauthorizedHandler()
  }

  let payload = null
  try {
    payload = await response.json()
  } catch {
    payload = null
  }

  if (!response.ok) {
    const errObj = payload?.error || payload?.detail
    if (errObj && typeof errObj === 'object') {
      throw new ApiError(errObj.message || 'Request failed.', {
        code: errObj.code || `HTTP_${response.status}`,
        status: response.status,
        details: errObj.details || {},
      })
    }
    if (Array.isArray(payload?.detail) && payload.detail[0]?.msg) {
      throw new ApiError(payload.detail[0].msg, {
        code: 'VALIDATION_ERROR',
        status: response.status,
      })
    }
    throw new ApiError(
      typeof payload?.detail === 'string'
        ? payload.detail
        : `Request failed with status ${response.status}.`,
      { code: `HTTP_${response.status}`, status: response.status },
    )
  }

  return payload
}

// Health
export const fetchHealth = () => apiRequest('/api/health', { auth: false })

// Auth & Profile
export const loginUser = (credentials) =>
  apiRequest('/api/auth/login', { method: 'POST', body: credentials, auth: false })

export const registerUser = (payload) =>
  apiRequest('/api/auth/register', { method: 'POST', body: payload, auth: false })

export const getMe = () => apiRequest('/api/auth/me')
export const getProfile = () => apiRequest('/api/profile')
export const updateProfile = (payload) =>
  apiRequest('/api/profile', { method: 'PATCH', body: payload })

// Cart
export const getCart = () => apiRequest('/api/cart')
export const addCartItem = (payload) =>
  apiRequest('/api/cart/items', { method: 'POST', body: payload })
export const updateCartItem = (itemId, quantity) =>
  apiRequest(`/api/cart/items/${itemId}`, { method: 'PATCH', body: { quantity } })
export const removeCartItem = (itemId) =>
  apiRequest(`/api/cart/items/${itemId}`, { method: 'DELETE' })
export const clearCart = () => apiRequest('/api/cart/items', { method: 'DELETE' })

// Chat & Conversations
export const listConversations = () => apiRequest('/api/chat/conversations')
export const createConversation = (title) =>
  apiRequest('/api/chat/conversations', {
    method: 'POST',
    body: title ? { title } : {},
  })
export const getConversation = (conversationId) =>
  apiRequest(`/api/chat/conversations/${conversationId}`)

export const sendChatMessage = (conversationId, message, { signal } = {}) =>
  apiRequest(`/api/chat/conversations/${conversationId}/messages`, {
    method: 'POST',
    body: { message },
    signal,
  })

export const streamChatMessage = (conversationId, message, { signal, onEvent } = {}) => {
  const token = getStoredToken()
  return streamSseRequest(
    `${API_BASE_URL}/api/chat/conversations/${conversationId}/stream`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ message }),
      signal,
      onEvent,
      onUnauthorized: () => {
        setStoredToken(null)
        if (unauthorizedHandler) unauthorizedHandler()
      },
    },
  )
}

// Orders & Live Tracking
export const listOrders = (limit = 20, offset = 0) =>
  apiRequest(`/api/orders?limit=${limit}&offset=${offset}`)
export const getLatestOrder = () => apiRequest('/api/orders/latest')
export const getOrderDetail = (orderId) => apiRequest(`/api/orders/${orderId}`)
export const trackOrder = (orderId) => apiRequest(`/api/orders/${orderId}/track`)
export const cancelOrder = (orderId, reason) =>
  apiRequest(`/api/orders/${orderId}/cancel`, {
    method: 'POST',
    body: reason ? { reason } : {},
  })

export const streamOrderStatus = (orderId, { signal, onEvent } = {}) => {
  const token = getStoredToken()
  return streamSseRequest(`${API_BASE_URL}/api/orders/${orderId}/stream`, {
    method: 'GET',
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    signal,
    onEvent,
    onUnauthorized: () => {
      setStoredToken(null)
      if (unauthorizedHandler) unauthorizedHandler()
    },
  })
}

export { API_BASE_URL }
