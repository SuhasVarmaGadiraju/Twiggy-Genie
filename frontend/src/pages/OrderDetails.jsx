import { ArrowLeft, Clock, Loader2, Menu, Radio } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import ErrorBanner from '../components/common/ErrorBanner'
import StatusBadge from '../components/common/StatusBadge'
import Sidebar from '../components/layout/Sidebar'
import CancelOrderDialog from '../components/orders/CancelOrderDialog'
import OrderTimeline from '../components/orders/OrderTimeline'
import { useAuth } from '../hooks/useAuth'
import { useOrderTracking } from '../hooks/useOrderTracking'
import { cancelOrder } from '../lib/api'
import { formatDateTime, formatINR, shortOrderId } from '../lib/formatters'

export default function OrderDetails() {
  const { orderId } = useParams()
  const { user, profile, logout } = useAuth()
  const [navOpen, setNavOpen] = useState(false)
  const [cancelOpen, setCancelOpen] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [actionError, setActionError] = useState('')

  const { tracking, loading, error, streamConnected, refresh } =
    useOrderTracking(orderId)

  const order = tracking?.order

  const handleConfirmCancel = async (reason) => {
    setCancelling(true)
    setActionError('')
    try {
      await cancelOrder(orderId, reason)
      setCancelOpen(false)
      await refresh()
    } catch (err) {
      setActionError(err.message || 'Unable to cancel order.')
      setCancelOpen(false)
    } finally {
      setCancelling(false)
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
        <span className="text-sm font-semibold text-stone-900">Order Tracking</span>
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
        <div className="mx-auto max-w-3xl space-y-5">
          <Link
            to="/orders"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-stone-600 hover:text-stone-900"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Order History
          </Link>

          <ErrorBanner
            message={actionError || error}
            onDismiss={() => setActionError('')}
          />

          {loading && !order ? (
            <div className="flex items-center justify-center rounded-2xl border border-[#E7E0D6] bg-white py-16 text-sm text-stone-500">
              <Loader2 className="mr-2 h-4 w-4 animate-spin text-orange-600" />
              Loading order tracking...
            </div>
          ) : order ? (
            <div className="space-y-5">
              <div className="rounded-2xl border border-[#E7E0D6] bg-white p-6">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#E7E0D6] pb-4">
                  <div>
                    <div className="flex items-center gap-2.5">
                      <h1 className="text-lg font-semibold text-stone-900">
                        {order.restaurant_name}
                      </h1>
                      <span className="rounded-md bg-[#FAF7F2] px-2 py-0.5 text-xs font-medium text-stone-600">
                        {shortOrderId(order.id)}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-stone-500">
                      Placed {formatDateTime(order.placed_at)} · {order.delivery_city}
                      {order.delivery_address ? ` · ${order.delivery_address}` : ''}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    {streamConnected && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-medium text-emerald-700">
                        <Radio className="h-3 w-3 animate-pulse" />
                        Live
                      </span>
                    )}
                    <StatusBadge status={order.status} />
                  </div>
                </div>

                <div className="my-5">
                  <OrderTimeline
                    status={order.status}
                    statusHistory={order.status_history}
                  />
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-[#FAF7F2] px-4 py-3 text-xs text-stone-600">
                  <span className="flex items-center gap-1.5">
                    <Clock className="h-4 w-4 text-orange-600" />
                    Estimated delivery: {order.estimated_eta_minutes} minutes
                  </span>
                  <span>
                    {tracking?.simulation_note ||
                      'Order status progression is simulated for demonstration.'}
                  </span>
                </div>

                {order.cancellable && (
                  <div className="mt-4 flex justify-end">
                    <button
                      type="button"
                      onClick={() => setCancelOpen(true)}
                      className="rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-xs font-medium text-red-700 hover:bg-red-100"
                    >
                      Cancel order
                    </button>
                  </div>
                )}
              </div>

              <div className="rounded-2xl border border-[#E7E0D6] bg-white p-6">
                <h2 className="text-sm font-semibold text-stone-900">Ordered Items</h2>
                <ul className="mt-3 space-y-2 text-sm text-stone-700">
                  {order.items.map((item) => (
                    <li
                      key={item.id}
                      className="flex items-center justify-between border-b border-[#E7E0D6] pb-2 last:border-b-0 last:pb-0"
                    >
                      <span>
                        {item.quantity} × {item.dish_name}
                      </span>
                      <span className="font-medium">{formatINR(item.subtotal)}</span>
                    </li>
                  ))}
                </ul>
                <div className="mt-4 flex items-center justify-between border-t border-[#E7E0D6] pt-3 text-sm font-semibold text-stone-900">
                  <span>Total</span>
                  <span>{formatINR(order.total_amount)}</span>
                </div>
              </div>
            </div>
          ) : null}
        </div>
      </main>

      <CancelOrderDialog
        open={cancelOpen}
        submitting={cancelling}
        onConfirm={handleConfirmCancel}
        onClose={() => setCancelOpen(false)}
      />
    </div>
  )
}
