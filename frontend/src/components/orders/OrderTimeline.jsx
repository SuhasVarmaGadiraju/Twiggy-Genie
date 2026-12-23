import { Check, Circle, XCircle } from 'lucide-react'
import { ORDER_STAGES } from '../../lib/constants'
import { formatDateTime } from '../../lib/formatters'

export default function OrderTimeline({ status, statusHistory = [] }) {
  const historyMap = new Map(
    statusHistory.map((ev) => [ev.status, ev.recorded_at]),
  )

  if (status === 'CANCELLED') {
    return (
      <div className="rounded-2xl border border-stone-200 bg-stone-50 p-4">
        <div className="flex items-center gap-2.5 text-stone-800">
          <XCircle className="h-5 w-5 text-stone-600" />
          <p className="text-sm font-semibold">Order Cancelled</p>
        </div>
        <ul className="mt-3 space-y-1.5 text-xs text-stone-600">
          {statusHistory.map((ev) => (
            <li key={ev.status} className="flex justify-between">
              <span>{ev.status.replace(/_/g, ' ')}</span>
              <span>{formatDateTime(ev.recorded_at)}</span>
            </li>
          ))}
        </ul>
      </div>
    )
  }

  const activeIdx = ORDER_STAGES.findIndex((s) => s.key === status)

  return (
    <ol className="space-y-3" aria-label="Order progress timeline">
      {ORDER_STAGES.map((stage, idx) => {
        const recordedAt = historyMap.get(stage.key)
        const isCompleted = idx <= activeIdx || Boolean(recordedAt)
        const isCurrent = stage.key === status
        return (
          <li key={stage.key} className="flex items-start gap-3">
            <div
              className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border ${
                isCompleted
                  ? 'border-orange-600 bg-orange-600 text-white'
                  : 'border-stone-300 bg-white text-stone-400'
              }`}
            >
              {isCompleted ? (
                <Check className="h-3.5 w-3.5" />
              ) : (
                <Circle className="h-2.5 w-2.5" />
              )}
            </div>
            <div className="flex flex-1 items-center justify-between gap-2 border-b border-[#E7E0D6] pb-2.5">
              <div>
                <p
                  className={`text-sm font-medium ${
                    isCurrent
                      ? 'text-orange-700'
                      : isCompleted
                        ? 'text-stone-900'
                        : 'text-stone-400'
                  }`}
                >
                  {stage.label}
                </p>
              </div>
              <span className="text-xs text-stone-500">
                {recordedAt ? formatDateTime(recordedAt) : 'Pending'}
              </span>
            </div>
          </li>
        )
      })}
    </ol>
  )
}
