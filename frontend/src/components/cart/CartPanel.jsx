import { Clock, Minus, Plus, ShoppingBag, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { formatINR } from '../../lib/formatters'
import ErrorBanner from '../common/ErrorBanner'

export default function CartPanel({
  cart,
  loading,
  mutating,
  error,
  onDismissError,
  onChangeQuantity,
  onRemoveItem,
  onClearCart,
  onRequestPreview,
  disablePreviewAction,
}) {
  const [confirmClear, setConfirmClear] = useState(false)
  const items = cart?.items || []
  const isEmpty = items.length === 0

  return (
    <aside
      aria-label="Live cart"
      className="flex h-full flex-col border-l border-[#E7E0D6] bg-white"
    >
      <div className="flex items-center justify-between border-b border-[#E7E0D6] px-4 py-3.5">
        <div className="flex items-center gap-2">
          <ShoppingBag className="h-4 w-4 text-orange-600" />
          <h2 className="text-sm font-semibold text-stone-900">Your Cart</h2>
        </div>
        {!isEmpty && !confirmClear && (
          <button
            type="button"
            disabled={mutating}
            onClick={() => setConfirmClear(true)}
            className="text-xs font-medium text-stone-500 hover:text-red-600 disabled:opacity-50"
          >
            Clear cart
          </button>
        )}
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        <ErrorBanner message={error} onDismiss={onDismissError} />

        {confirmClear && (
          <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-900">
            <p className="font-medium">Clear all items from your cart?</p>
            <div className="mt-2 flex gap-2">
              <button
                type="button"
                disabled={mutating}
                onClick={async () => {
                  await onClearCart()
                  setConfirmClear(false)
                }}
                className="rounded-lg bg-red-600 px-3 py-1 font-medium text-white hover:bg-red-700"
              >
                Yes, clear
              </button>
              <button
                type="button"
                onClick={() => setConfirmClear(false)}
                className="rounded-lg border border-stone-300 bg-white px-3 py-1 font-medium text-stone-700"
              >
                Keep items
              </button>
            </div>
          </div>
        )}

        {loading && !cart ? (
          <p className="py-10 text-center text-sm text-stone-500">Loading cart...</p>
        ) : isEmpty ? (
          <div className="rounded-2xl border border-dashed border-[#E7E0D6] bg-[#FAF7F2] px-4 py-10 text-center">
            <ShoppingBag className="mx-auto mb-2 h-7 w-7 text-stone-400" />
            <p className="text-sm font-medium text-stone-700">Your cart is empty</p>
            <p className="mt-1 text-xs text-stone-500">
              Ask Genie to search restaurants and add eligible dishes.
            </p>
          </div>
        ) : (
          <>
            {cart.restaurant && (
              <div className="rounded-xl bg-[#FAF7F2] px-3.5 py-2.5">
                <p className="text-sm font-semibold text-stone-900">
                  {cart.restaurant.name}
                </p>
                <p className="text-xs text-stone-500">
                  {cart.restaurant.cuisine} · {cart.restaurant.city}
                </p>
              </div>
            )}

            {cart.validation_errors?.length > 0 && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                {cart.validation_errors.map((issue) => (
                  <p key={issue.code}>{issue.message}</p>
                ))}
              </div>
            )}

            <ul className="space-y-2.5">
              {items.map((item) => (
                <li
                  key={item.id}
                  className="rounded-xl border border-[#E7E0D6] p-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-medium text-stone-900">
                        {item.name}
                      </p>
                      <p className="mt-0.5 text-xs text-stone-500">
                        {formatINR(item.unit_price)} each · {item.veg_type}
                        {item.jain_friendly ? ' · Jain' : ''}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={mutating}
                      onClick={() => onRemoveItem(item.id)}
                      aria-label={`Remove ${item.name}`}
                      className="rounded-lg p-1 text-stone-400 hover:bg-red-50 hover:text-red-600 disabled:opacity-50"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>

                  <div className="mt-2.5 flex items-center justify-between">
                    <div className="inline-flex items-center rounded-lg border border-[#E7E0D6] bg-[#FAF7F2]">
                      <button
                        type="button"
                        disabled={mutating}
                        onClick={() => onChangeQuantity(item.id, item.quantity - 1)}
                        aria-label={`Decrease ${item.name} quantity`}
                        className="p-1.5 text-stone-700 hover:bg-stone-200/60 disabled:opacity-50"
                      >
                        <Minus className="h-3.5 w-3.5" />
                      </button>
                      <span className="min-w-[28px] text-center text-xs font-semibold text-stone-900">
                        {item.quantity}
                      </span>
                      <button
                        type="button"
                        disabled={mutating}
                        onClick={() => onChangeQuantity(item.id, item.quantity + 1)}
                        aria-label={`Increase ${item.name} quantity`}
                        className="p-1.5 text-stone-700 hover:bg-stone-200/60 disabled:opacity-50"
                      >
                        <Plus className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <span className="text-sm font-semibold text-stone-900">
                      {formatINR(item.subtotal)}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>

      {!isEmpty && (
        <div className="border-t border-[#E7E0D6] bg-[#FAF7F2] p-4 space-y-2.5">
          <div className="flex items-center justify-between text-xs text-stone-600">
            <span className="flex items-center gap-1">
              <Clock className="h-3.5 w-3.5 text-orange-600" />
              Estimated ETA
            </span>
            <span className="font-medium text-stone-800">
              {cart.estimated_eta_minutes != null
                ? `${cart.estimated_eta_minutes} min`
                : '—'}
            </span>
          </div>

          {cart.applicable_budget != null && (
            <div className="flex items-center justify-between text-xs text-stone-600">
              <span>Remaining budget</span>
              <span
                className={`font-medium ${
                  (cart.remaining_budget ?? 0) < 0
                    ? 'text-red-600'
                    : 'text-emerald-700'
                }`}
              >
                {formatINR(cart.remaining_budget)} of {formatINR(cart.applicable_budget)}
              </span>
            </div>
          )}

          <div className="flex items-center justify-between border-t border-[#E7E0D6] pt-2 text-sm font-semibold text-stone-900">
            <span>Total</span>
            <span>{formatINR(cart.total_amount)}</span>
          </div>

          {onRequestPreview && (
            <button
              type="button"
              disabled={mutating || disablePreviewAction}
              onClick={onRequestPreview}
              className="w-full rounded-xl bg-stone-900 px-4 py-2.5 text-sm font-medium text-white transition hover:bg-stone-800 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Preview Order with Genie
            </button>
          )}
        </div>
      )}
    </aside>
  )
}
