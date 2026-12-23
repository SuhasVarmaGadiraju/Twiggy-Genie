export function formatINR(amount) {
  if (amount === null || amount === undefined || Number.isNaN(Number(amount))) {
    return '₹0'
  }
  return `₹${Number(amount).toLocaleString('en-IN')}`
}

export function formatDateTime(isoString) {
  if (!isoString) return ''
  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString('en-IN', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function formatTime(isoString) {
  if (!isoString) return ''
  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleTimeString('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

export function shortOrderId(id) {
  if (!id) return ''
  return `#${String(id).slice(0, 8).toUpperCase()}`
}

export function normalizeApiError(err, fallback = 'Something went wrong. Please try again.') {
  if (!err) return { code: 'UNKNOWN_ERROR', message: fallback }
  if (typeof err === 'string') return { code: 'ERROR', message: err }
  return {
    code: err.code || 'ERROR',
    message: err.message || fallback,
    status: err.status,
  }
}
