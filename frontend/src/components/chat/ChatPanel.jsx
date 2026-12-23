import { ArrowRight, CheckCircle2, Loader2, Send, Sparkles } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { STARTER_PROMPTS } from '../../lib/constants'
import { formatINR } from '../../lib/formatters'
import ErrorBanner from '../common/ErrorBanner'
import StatusBadge from '../common/StatusBadge'
import OrderPreviewCard from './OrderPreviewCard'
import SafeMarkdown from './SafeMarkdown'
import ToolTrace from './ToolTrace'

export default function ChatPanel({
  profile,
  messages,
  convState,
  loadingConv,
  streaming,
  liveTools,
  livePreview,
  highValueNotice,
  placedOrder,
  error,
  onDismissError,
  onSendMessage,
  onInvalidatePreview,
}) {
  const [input, setInput] = useState('')
  const bottomRef = useRef(null)
  const inputRef = useRef(null)

  useEffect(() => {
    if (typeof bottomRef.current?.scrollIntoView === 'function') {
      bottomRef.current.scrollIntoView({ behavior: 'smooth' })
    }
  }, [messages, liveTools, livePreview, placedOrder])

  const handleSubmit = (e) => {
    e.preventDefault()
    if (!input.trim() || streaming) return
    const text = input
    setInput('')
    onSendMessage(text)
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSubmit(e)
    }
  }

  const workflowState = convState?.workflow_state || 'IDLE'

  return (
    <section
      aria-label="Genie chat"
      className="flex min-h-0 flex-1 flex-col bg-[#FAF7F2]"
    >
      <header className="flex items-center justify-between border-b border-[#E7E0D6] bg-white px-5 py-3.5">
        <div>
          <h1 className="text-base font-semibold text-stone-900">Genie Assistant</h1>
          <p className="text-xs text-stone-500">
            {profile
              ? `${profile.city} · ${profile.diet}${
                  profile.allergens?.length
                    ? ` · No ${profile.allergens.join(', ')}`
                    : ''
                }${profile.budget ? ` · Budget ${formatINR(profile.budget)}` : ''}`
              : 'Profile guardrails active'}
          </p>
        </div>
        {streaming && (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-orange-50 px-3 py-1 text-xs font-medium text-orange-700">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            Working...
          </span>
        )}
      </header>

      <div className="flex-1 space-y-4 overflow-y-auto px-4 py-5 sm:px-6">
        <ErrorBanner message={error} onDismiss={onDismissError} />

        {loadingConv ? (
          <div className="flex items-center justify-center py-16 text-sm text-stone-500">
            <Loader2 className="mr-2 h-4 w-4 animate-spin text-orange-600" />
            Loading conversation...
          </div>
        ) : messages.length === 0 ? (
          <div className="mx-auto max-w-xl py-10 text-center">
            <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-orange-100 text-orange-600">
              <Sparkles className="h-6 w-6" />
            </div>
            <h2 className="text-lg font-semibold text-stone-900">
              What would you like to eat today?
            </h2>
            <p className="mt-1.5 text-sm text-stone-600">
              Ask Genie to find dishes, compare menus, manage your cart, or track an
              order. Your saved diet, allergen, and budget rules are always enforced.
            </p>
            <div className="mt-6 grid gap-2.5 sm:grid-cols-2">
              {STARTER_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={streaming}
                  onClick={() => onSendMessage(prompt)}
                  className="rounded-xl border border-[#E7E0D6] bg-white px-3.5 py-3 text-left text-xs font-medium text-stone-700 transition hover:border-orange-300 hover:bg-orange-50/50 disabled:opacity-50"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="mx-auto max-w-2xl space-y-4">
            {messages.map((msg) => {
              const isUser = msg.role === 'user'
              return (
                <div
                  key={msg.id}
                  className={`flex flex-col ${isUser ? 'items-end' : 'items-start'}`}
                >
                  {!isUser && msg.tool_metadata?.length > 0 && (
                    <div className="mb-1.5 w-full max-w-xl">
                      <ToolTrace tools={msg.tool_metadata} title="Tools used" />
                    </div>
                  )}
                  <div
                    className={`max-w-xl rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                      isUser
                        ? 'whitespace-pre-wrap bg-orange-600 text-white'
                        : 'border border-[#E7E0D6] bg-white text-stone-800'
                    }`}
                  >
                    {isUser ? msg.content : <SafeMarkdown content={msg.content} />}
                  </div>
                </div>
              )
            })}

            {streaming && liveTools.length > 0 && (
              <div className="max-w-xl">
                <ToolTrace tools={liveTools} title="Live Genie activity" />
              </div>
            )}

            {(livePreview ||
              workflowState === 'AWAITING_ORDER_CONFIRMATION' ||
              workflowState === 'AWAITING_HIGH_VALUE_CONFIRMATION') && (
              <div className="max-w-xl">
                <OrderPreviewCard
                  preview={livePreview}
                  workflowState={workflowState}
                  highValueNotice={highValueNotice}
                  disabled={streaming}
                  onConfirm={(confirmPhrase) => onSendMessage(confirmPhrase)}
                  onContinueEditing={() => {
                    onInvalidatePreview()
                    inputRef.current?.focus()
                  }}
                />
              </div>
            )}

            {placedOrder && (
              <div className="max-w-xl rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <CheckCircle2 className="h-5 w-5 text-emerald-600" />
                    <div>
                      <p className="text-sm font-semibold text-stone-900">
                        Order placed at {placedOrder.restaurant_name}
                      </p>
                      <p className="text-xs text-stone-600">
                        Total {formatINR(placedOrder.total_amount)} · ETA{' '}
                        {placedOrder.estimated_eta_minutes} min
                      </p>
                    </div>
                  </div>
                  <StatusBadge status={placedOrder.status} />
                </div>
                <Link
                  to={`/orders/${placedOrder.id}`}
                  className="mt-3 inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-800 hover:underline"
                >
                  Track live simulated delivery
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            )}
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <form
        onSubmit={handleSubmit}
        className="border-t border-[#E7E0D6] bg-white p-3 sm:px-6 sm:py-4"
      >
        <div className="mx-auto flex max-w-2xl items-end gap-2.5">
          <label htmlFor="genie-chat-input" className="sr-only">
            Message Genie
          </label>
          <textarea
            id="genie-chat-input"
            ref={inputRef}
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask Genie for food, edit your cart, or confirm an order..."
            className="max-h-36 min-h-[44px] flex-1 resize-none rounded-xl border border-[#E7E0D6] bg-[#FAF7F2] px-3.5 py-2.5 text-sm text-stone-900 placeholder:text-stone-400 focus:border-orange-500 focus:bg-white focus:outline-none"
          />
          <button
            type="submit"
            disabled={streaming || !input.trim()}
            aria-label="Send message"
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-orange-600 text-white transition hover:bg-orange-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {streaming ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Send className="h-4 w-4" />
            )}
          </button>
        </div>
      </form>
    </section>
  )
}
