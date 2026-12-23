import { CheckCircle2, ChevronDown, ChevronRight, Loader2, XCircle } from 'lucide-react'
import { useState } from 'react'
import { TOOL_LABELS } from '../../lib/constants'

export default function ToolTrace({ tools = [], title = 'Genie activity' }) {
  const [expanded, setExpanded] = useState(false)
  if (!tools || tools.length === 0) return null

  return (
    <div className="rounded-xl border border-[#E7E0D6] bg-[#FAF7F2] px-3.5 py-2.5 text-xs">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full items-center justify-between gap-2 text-left font-medium text-stone-700"
      >
        <span className="flex items-center gap-2">
          {tools.some((t) => t.status === 'running') ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-orange-600" />
          ) : (
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
          )}
          <span>
            {title} ({tools.length})
          </span>
        </span>
        {expanded ? (
          <ChevronDown className="h-3.5 w-3.5 text-stone-400" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5 text-stone-400" />
        )}
      </button>

      {expanded && (
        <ul className="mt-2 space-y-1.5 border-t border-[#E7E0D6] pt-2">
          {tools.map((item, idx) => {
            const name = item.tool || 'tool'
            const friendly = TOOL_LABELS[name] || item.label || name
            const isError = item.status === 'error' || item.is_error || item.blocked
            const isRunning = item.status === 'running'
            return (
              <li
                key={item.id || `${name}-${idx}`}
                className="flex items-start justify-between gap-2 text-stone-600"
              >
                <span className="flex items-center gap-1.5">
                  {isRunning ? (
                    <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-orange-600" />
                  ) : isError ? (
                    <XCircle className="h-3.5 w-3.5 shrink-0 text-red-600" />
                  ) : (
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                  )}
                  <span>{friendly}</span>
                </span>
                <span className="shrink-0 text-[11px] text-stone-400">
                  {item.error?.code || item.error_code
                    ? item.error?.code || item.error_code
                    : item.duration_ms != null
                      ? `${item.duration_ms}ms`
                      : ''}
                </span>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
