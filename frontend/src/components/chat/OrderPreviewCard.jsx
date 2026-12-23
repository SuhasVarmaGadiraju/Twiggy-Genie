import { AlertTriangle, Clock, ShieldCheck } from 'lucide-react'
import { formatINR, formatTime } from '../../lib/formatters'

export default function OrderPreviewCard({
  preview,
  workflowState,
  highValueNotice,
  disabled,
  onConfirm,
  onContinueEditing,
}) {
  const isHighValueStage = workflowState === 'AWAITING_HIGH_VALUE_CONFIRMATION'
  const isAwaitingConfirm =
    workflowState === 'AWAITING_ORDER_CONFIRMATION' || isHighValueStage

  if (!isAwaitingConfirm && !preview) return null

  return (
    <div
      className={`rounded-2xl border p-4 ${
        isHighValueStage
          ? 'border-amber-300 bg-amber-50/70'
          : 'border-orange-200 bg-orange-50/60'
      }`}
    >
      <div className="mb-3 flex items-start justify-between gap-3">
        <div className="flex items-center gap-2">
          {isHighValueStage ? (
            <AlertTriangle className="h-5 w-5 text-amber-600" />
          ) : (
            <ShieldCheck className="h-5 w-5 text-orange-600" />
          )}
          <div>
            <h3 className="text-sm font-semibold text-stone-900">
              {isHighValueStage
                ? 'High-Value Order — Second Confirmation Required'
                : 'Order Preview — Ready for Confirmation'}
            </h3>
            {preview?.restaurant?.name && (
              <p className="text-xs text-stone-600">
                {preview.restaurant.name} · {preview.restaurant.city}
              </p>
            )}
          </div>
        </div>
        {preview?.estimated_eta_minutes != null && (
          <span className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-xs font-medium text-stone-700 ring-1 ring-stone-200">
            <Clock className="h-3.5 w-3.5 text-orange-600" />
            {preview.estimated_eta_minutes} min
          </span>
        )}
      </div>

      {preview?.items?.length > 0 && (
        <ul className="mb-3 space-y-1.5 border-y border-stone-200/80 py-2.5 text-sm">
          {preview.items.map((item) => (
            <li
              key={item.item_id || item.dish_id}
              className="flex items-center justify-between gap-2 text-stone-800"
            >
              <span>
                {item.quantity} × {item.dish_name}
              </span>
              <span className="font-medium">{formatINR(item.subtotal)}</span>
            </li>
          ))}
        </ul>
      )}

      {isHighValueStage && (
        <p className="mb-3 rounded-xl bg-white/90 px-3 py-2 text-xs text-amber-900 ring-1 ring-amber-200">
          {highValueNotice?.message ||
            'This order exceeds ₹2,000. Please provide a separate, deliberate second confirmation before placement.'}
        </p>
      )}

      <div className="mb-3 flex items-center justify-between text-sm">
        <span className="font-medium text-stone-700">Validated Total</span>
        <span className="text-base font-semibold text-stone-900">
          {formatINR(preview?.total_amount ?? highValueNotice?.total_amount ?? 0)}
        </span>
      </div>

      {preview?.expires_at && (
        <p className="mb-3 text-xs text-stone-500">
          Preview expires at {formatTime(preview.expires_at)}
        </p>
      )}

      {isAwaitingConfirm && (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={disabled}
            onClick={() =>
              onConfirm(isHighValueStage ? 'Confirm order' : 'Yes, place the order.')
            }
            className={`rounded-xl px-4 py-2 text-sm font-medium text-white transition disabled:cursor-not-allowed disabled:opacity-50 ${
              isHighValueStage
                ? 'bg-amber-700 hover:bg-amber-800'
                : 'bg-orange-600 hover:bg-orange-700'
            }`}
          >
            {isHighValueStage
              ? 'Confirm High-Value Order'
              : 'Confirm & Place Order'}
          </button>
          <button
            type="button"
            disabled={disabled}
            onClick={onContinueEditing}
            className="rounded-xl border border-stone-300 bg-white px-4 py-2 text-sm font-medium text-stone-700 transition hover:bg-stone-50 disabled:opacity-50"
          >
            Continue editing
          </button>
        </div>
      )}
    </div>
  )
}
