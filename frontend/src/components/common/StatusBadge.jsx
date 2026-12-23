const STATUS_STYLES = {
  PLACED: 'border-amber-200 bg-amber-50 text-amber-800',
  ACCEPTED: 'border-orange-200 bg-orange-50 text-orange-800',
  PREPARING: 'border-sky-200 bg-sky-50 text-sky-800',
  OUT_FOR_DELIVERY: 'border-indigo-200 bg-indigo-50 text-indigo-800',
  DELIVERED: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  CANCELLED: 'border-stone-300 bg-stone-100 text-stone-600',
}

export default function StatusBadge({ status }) {
  const style =
    STATUS_STYLES[status] || 'border-stone-200 bg-stone-100 text-stone-700'
  const label = String(status || '').replace(/_/g, ' ')

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium tracking-wide ${style}`}
    >
      {label}
    </span>
  )
}
