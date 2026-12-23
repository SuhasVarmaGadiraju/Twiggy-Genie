import { useCallback, useEffect, useState } from 'react'
import {
  clearCart,
  getCart,
  removeCartItem,
  updateCartItem,
} from '../lib/api'

export function useCart(isAuthenticated) {
  const [cart, setCart] = useState(null)
  const [loading, setLoading] = useState(false)
  const [mutating, setMutating] = useState(false)
  const [error, setError] = useState(null)

  const refreshCart = useCallback(async () => {
    if (!isAuthenticated) {
      setCart(null)
      return null
    }
    setLoading(true)
    try {
      const data = await getCart()
      setCart(data)
      setError(null)
      return data
    } catch (err) {
      setError(err.message || 'Unable to load cart.')
      return null
    } finally {
      setLoading(false)
    }
  }, [isAuthenticated])

  useEffect(() => {
    refreshCart()
  }, [refreshCart])

  const changeQuantity = useCallback(async (itemId, nextQuantity) => {
    setMutating(true)
    setError(null)
    try {
      const updated =
        nextQuantity <= 0
          ? await removeCartItem(itemId)
          : await updateCartItem(itemId, nextQuantity)
      setCart(updated)
      return { ok: true, cart: updated }
    } catch (err) {
      setError(err.message || 'Could not update item quantity.')
      return { ok: false, error: err }
    } finally {
      setMutating(false)
    }
  }, [])

  const removeItem = useCallback(async (itemId) => {
    setMutating(true)
    setError(null)
    try {
      const updated = await removeCartItem(itemId)
      setCart(updated)
      return { ok: true, cart: updated }
    } catch (err) {
      setError(err.message || 'Could not remove item.')
      return { ok: false, error: err }
    } finally {
      setMutating(false)
    }
  }, [])

  const emptyCart = useCallback(async () => {
    setMutating(true)
    setError(null)
    try {
      const updated = await clearCart()
      setCart(updated)
      return { ok: true, cart: updated }
    } catch (err) {
      setError(err.message || 'Could not clear cart.')
      return { ok: false, error: err }
    } finally {
      setMutating(false)
    }
  }, [])

  return {
    cart,
    setCart,
    loading,
    mutating,
    error,
    setError,
    refreshCart,
    changeQuantity,
    removeItem,
    emptyCart,
  }
}
