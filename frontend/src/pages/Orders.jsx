import { ArrowRight, ClipboardList, Copy, Loader2, Menu } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import ErrorBanner from '../components/common/ErrorBanner'
import StatusBadge from '../components/common/StatusBadge'
import Sidebar from '../components/layout/Sidebar'
import CancelOrderDialog from '../components/orders/CancelOrderDialog'
import { useAuth } from '../hooks/useAuth'
import { cancelOrder, listOrders } from '../lib/api'
import { formatDateTime, formatINR, shortOrderId } from '../lib/formatters'

export default function Orders() {
  const { user, profile, logout } = useAuth()
  const [navOpen, setNavOpen] = useState(false)
  const [orders, setOrders] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [cancelTargetId, setCancelTargetId] = useState(null)
  const [cancelling, setCancelling] = useState(false)
  const [copiedId, setCopiedId] = useState(null)

  const loadOrders = useCallback(async () => {
    setLoading(true)
    try {
      const data = await listOrders(50, 0)
      setOrders(data.items || [])
      setError('')
    } catch (err) {
      setError(err.message || 'Unable to load orders.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadOrders()
  }, [loadOrders])

  const handleConfirmCancel = async (reason) => {
    if (!cancelTargetId) return
    setCancelling(true)
    try {
      await cancelOrder(cancelTargetId, reason)
      setCancelTargetId(null)
      await loadOrders()
    } catch (err) {
      setError(err.message || 'Could not cancel order.')
      setCancelTargetId(null)
    } finally {
      setCancelling(false)
    }
  }

  const handleCopyId = async (orderId) => {
    try {
      await navigator.clipboard.writeText(orderId)
      setCopiedId(orderId)
      window.setTimeout(() => setCopiedId(null), 1500)
    } catch {
      // Ignore clipboard unavailability
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-[#FAF7F2] lg:flex-row">
      <div className="flex items-center justify-between border-b border-[#E7E0D6] bg-white px-4 py-3 lg:hidden">
        <button
          type="button"
          onClick={() => setNavOpen(true)}
          aria-label="Open navigation"
          className="rounded-lg p-1.5 text-stone-700 hover:bg-stone-100"
        >
          <Menu className="h-5 w-5" />
        </button>
        <span className="text-sm font-semibold text-stone-900">Order History</span>
        <div className="w-8" />
      </div>

      <Sidebar
        user={user}
        profile={profile}
        onLogout={logout}
        open={navOpen}
        onClose={() => setNavOpen(false)}
      />

      <main className="flex-1 px-4 py-8 sm:px-8">
        <div className="mx-auto max-w-4xl">
          <div className="mb-6 flex items-center justify-between">
            <div>
              <h1 className="text-xl font-semibold text-stone-900">Order History</h1>
              <p className="mt-1 text-xs text-stone-500">
                Order status progression is simulated for demonstration.
              </p>
            </div>
            <Link
              to="/"
              className="rounded-xl bg-orange-600 px-4 py-2 text-xs font-medium text-white hover:bg-orange-700"
            >
              Order with Genie
            </Link>
          </div>

          <div className="mb-4">
            <ErrorBanner message={error} onDismiss={() => setError('')} />
          </div>

          {loading ? (
            <div className="flex items-center justify-center rounded-2xl border border-[#E7E0D6] bg-white py-16 text-sm text-stone-500">
              <Loader2 className="mr-2 h-4 w-4 animate-spin text-orange-600" />
              Loading your orders...
            </div>
          ) : orders.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-[#E7E0D6] bg-white px-6 py-16 text-center">
              <ClipboardList className="mx-auto mb-3 h-8 w-8 text-stone-400" />
              <p className="text-sm font-semibold text-stone-800">No orders yet</p>
              <p className="mt-1 text-xs text-stone-500">
                Start a conversation with Genie to discover restaurants and place your first
                order.
              </p>
            </div>
          ) : (
            <ul className="space-y-4">
              {orders.map((order) => (
                <li
                  key={order.id}
                  className="rounded-2xl border border-[#E7E0D6] bg-white p-5"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#E7E0D6] pb-3.5">
                    <div>
                      <div className="flex items-center gap-2">
                        <h2 className="text-base font-semibold text-stone-900">
                          {order.restaurant_name}
                        </h2>
                        <button
                          type="button"
                          onClick={() => handleCopyId(order.id)}
                          title="Copy full order ID"
                          className="inline-flex items-center gap-1 rounded-md bg-[#FAF7F2] px-2 py-0.5 text-xs font-medium text-stone-600 hover:bg-stone-200/70"
                        >
                          {shortOrderId(order.id)}
                          <Copy className="h-3 w-3" />
                        </button>
                        {copiedId === order.id && (
                          <span className="text-[11px] text-emerald-700">Copied</span>
                        )}
                      </div>
                      <p className="mt-0.5 text-xs text-stone-500">
                        Placed {formatDateTime(order.placed_at)} · {order.delivery_city}
                      </p>
                    </div>
                    <StatusBadge status={order.status} />
                  </div>

                  <ul className="my-3 space-y-1 text-sm text-stone-700">
                    {order.items.map((item) => (
                      <li key={item.id} className="flex justify-between">
                        <span>
                          {item.quantity} × {item.dish_name}
                        </span>
                        <span className="font-medium">{formatINR(item.subtotal)}</span>
                      </li>
                    ))}
                  </ul>

                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E7E0D6] pt-3">
                    <div className="text-sm font-semibold text-stone-900">
                      Total: {formatINR(order.total_amount)}
                    </div>
                    <div className="flex items-center gap-2.5">
                      {order.cancellable && (
                        <button
                          type="button"
                          onClick={() => setCancelTargetId(order.id)}
                          className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-1.5 text-xs font-medium text-red-700 hover:bg-red-100"
                        >
                          Cancel order
                        </button>
                      )}
                      <Link
                        to={`/orders/${order.id}`}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-stone-900 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-stone-800"
                      >
                        Track order
                        <ArrowRight className="h-3.5 w-3.5" />
                      </Link>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </main>

      <CancelOrderDialog
        open={Boolean(cancelTargetId)}
        submitting={cancelling}
        onConfirm={handleConfirmCancel}
        onClose={() => setCancelTargetId(null)}
      />
    </div>
  )
}
