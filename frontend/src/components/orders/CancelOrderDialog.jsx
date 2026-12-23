import { useState } from 'react'

export default function CancelOrderDialog({
  open,
  submitting,
  onConfirm,
  onClose,
}) {
  const [reason, setReason] = useState('')

  if (!open) return null

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="cancel-dialog-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-stone-900/40 p-4"
    >
      <div className="w-full max-w-md rounded-2xl border border-[#E7E0D6] bg-white p-6 shadow-sm">
        <h2
          id="cancel-dialog-title"
          className="text-base font-semibold text-stone-900"
        >
          Cancel this order?
        </h2>
        <p className="mt-1 text-sm text-stone-600">
          Orders can only be cancelled before they are out for delivery.
        </p>

        <div className="mt-4">
          <label
            htmlFor="cancel-reason"
            className="block text-xs font-medium text-stone-700"
          >
            Reason (optional)
          </label>
          <input
            id="cancel-reason"
            type="text"
            maxLength={255}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="e.g., Ordered by mistake"
            className="mt-1 w-full rounded-xl border border-[#E7E0D6] bg-[#FAF7F2] px-3 py-2 text-sm text-stone-900 focus:border-orange-500 focus:bg-white focus:outline-none"
          />
        </div>

        <div className="mt-5 flex justify-end gap-2.5">
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            className="rounded-xl border border-stone-300 bg-white px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
          >
            Keep order
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={() => onConfirm(reason.trim() || undefined)}
            className="rounded-xl bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
          >
            {submitting ? 'Cancelling...' : 'Confirm cancellation'}
          </button>
        </div>
      </div>
    </div>
  )
}
