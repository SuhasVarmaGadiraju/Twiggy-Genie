import { useCallback, useEffect, useState } from 'react'
import { streamOrderStatus, trackOrder } from '../lib/api'

const TERMINAL_STATUSES = new Set(['DELIVERED', 'CANCELLED'])

export function useOrderTracking(orderId) {
  const [tracking, setTracking] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [streamConnected, setStreamConnected] = useState(false)

  const refresh = useCallback(async () => {
    if (!orderId) return null
    try {
      const data = await trackOrder(orderId)
      setTracking(data)
      setError(null)
      return data
    } catch (err) {
      setError(err.message || 'Unable to load order tracking.')
      return null
    } finally {
      setLoading(false)
    }
  }, [orderId])

  useEffect(() => {
    if (!orderId) return undefined
    let active = true
    const controller = new AbortController()
    let fallbackTimer = null

    async function startTracking() {
      setLoading(true)
      try {
        setStreamConnected(true)
        await streamOrderStatus(orderId, {
          signal: controller.signal,
          onEvent: ({ type, data }) => {
            if (!active) return
            if (type === 'order_status' && data?.order) {
              setTracking(data)
              setLoading(false)
              setError(null)
            }
          },
        })
      } catch (err) {
        if (!active || err.name === 'AbortError') return
        setStreamConnected(false)
        const initial = await refresh()
        if (
          active &&
          initial?.order?.status &&
          !TERMINAL_STATUSES.has(initial.order.status)
        ) {
          fallbackTimer = window.setInterval(async () => {
            const next = await refresh()
            if (next?.order?.status && TERMINAL_STATUSES.has(next.order.status)) {
              window.clearInterval(fallbackTimer)
            }
          }, 3000)
        }
      } finally {
        if (active) setStreamConnected(false)
      }
    }

    startTracking()

    return () => {
      active = false
      controller.abort()
      if (fallbackTimer) window.clearInterval(fallbackTimer)
    }
  }, [orderId, refresh])

  return {
    tracking,
    loading,
    error,
    streamConnected,
    refresh,
  }
}
