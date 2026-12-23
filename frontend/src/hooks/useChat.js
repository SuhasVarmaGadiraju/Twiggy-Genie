import { useCallback, useEffect, useRef, useState } from 'react'
import {
  createConversation,
  getConversation,
  listConversations,
  streamChatMessage,
} from '../lib/api'

export function useChat({ isAuthenticated, onCartUpdate, onRefreshCart }) {
  const [conversations, setConversations] = useState([])
  const [activeConversationId, setActiveConversationId] = useState(null)
  const [messages, setMessages] = useState([])
  const [convState, setConvState] = useState(null)
  const [loadingList, setLoadingList] = useState(false)
  const [loadingConv, setLoadingConv] = useState(false)
  const [streaming, setStreaming] = useState(false)
  const [liveTools, setLiveTools] = useState([])
  const [livePreview, setLivePreview] = useState(null)
  const [highValueNotice, setHighValueNotice] = useState(null)
  const [placedOrder, setPlacedOrder] = useState(null)
  const [error, setError] = useState(null)

  const activeIdRef = useRef(null)
  const abortRef = useRef(null)

  const syncConversations = useCallback(async () => {
    if (!isAuthenticated) return []
    setLoadingList(true)
    try {
      const items = await listConversations()
      setConversations(items)
      return items
    } catch (err) {
      setError(err.message || 'Unable to load conversations.')
      return []
    } finally {
      setLoadingList(false)
    }
  }, [isAuthenticated])

  const selectConversation = useCallback(async (conversationId) => {
    if (abortRef.current) {
      abortRef.current.abort()
      abortRef.current = null
    }
    activeIdRef.current = conversationId
    setActiveConversationId(conversationId)
    setLiveTools([])
    setLivePreview(null)
    setHighValueNotice(null)
    setPlacedOrder(null)
    setError(null)

    if (!conversationId) {
      setMessages([])
      setConvState(null)
      return
    }

    setLoadingConv(true)
    try {
      const detail = await getConversation(conversationId)
      if (activeIdRef.current !== conversationId) return
      setMessages(detail.messages || [])
      setConvState(detail.state || null)
    } catch (err) {
      if (activeIdRef.current === conversationId) {
        setError(err.message || 'Unable to load conversation.')
      }
    } finally {
      if (activeIdRef.current === conversationId) {
        setLoadingConv(false)
      }
    }
  }, [])

  useEffect(() => {
    if (!isAuthenticated) {
      setConversations([])
      setActiveConversationId(null)
      setMessages([])
      setConvState(null)
      return
    }
    syncConversations().then((items) => {
      if (items.length > 0 && !activeIdRef.current) {
        selectConversation(items[0].id)
      }
    })
  }, [isAuthenticated, selectConversation, syncConversations])

  const startNewConversation = useCallback(async () => {
    setError(null)
    const conv = await createConversation()
    setConversations((prev) => [conv, ...prev])
    await selectConversation(conv.id)
    return conv
  }, [selectConversation])

  const invalidatePreview = useCallback(() => {
    setLivePreview(null)
    setHighValueNotice(null)
    setConvState((prev) =>
      prev
        ? {
            ...prev,
            workflow_state:
              prev.workflow_state === 'AWAITING_ORDER_CONFIRMATION' ||
              prev.workflow_state === 'AWAITING_HIGH_VALUE_CONFIRMATION'
                ? 'CART_READY'
                : prev.workflow_state,
            has_pending_confirmation: false,
            has_pending_high_value_challenge: false,
          }
        : prev,
    )
  }, [])

  const sendMessage = useCallback(
    async (rawText) => {
      const text = rawText.trim()
      if (!text || streaming) return

      setError(null)
      setStreaming(true)
      setLiveTools([])
      setHighValueNotice(null)

      let targetId = activeIdRef.current
      try {
        if (!targetId) {
          const created = await createConversation()
          targetId = created.id
          activeIdRef.current = targetId
          setActiveConversationId(targetId)
          setConversations((prev) => [created, ...prev])
        }

        const tempUserId = `temp-user-${Date.now()}`
        setMessages((prev) => [
          ...prev,
          {
            id: tempUserId,
            role: 'user',
            content: text,
            created_at: new Date().toISOString(),
          },
        ])

        const controller = new AbortController()
        abortRef.current = controller

        await streamChatMessage(targetId, text, {
          signal: controller.signal,
          onEvent: ({ type, data }) => {
            if (activeIdRef.current !== targetId) return

            if (type === 'tool_call_started') {
              setLiveTools((prev) => [
                ...prev,
                {
                  id: `${data.tool}-${prev.length}`,
                  tool: data.tool,
                  label: data.label || data.tool,
                  status: 'running',
                },
              ])
            } else if (type === 'tool_call_completed') {
              setLiveTools((prev) => {
                const idx = [...prev]
                  .reverse()
                  .findIndex((t) => t.tool === data.tool && t.status === 'running')
                if (idx === -1) return prev
                const realIdx = prev.length - 1 - idx
                const copy = [...prev]
                copy[realIdx] = {
                  ...copy[realIdx],
                  status: 'success',
                  duration_ms: data.duration_ms,
                }
                return copy
              })
            } else if (type === 'tool_call_failed') {
              setLiveTools((prev) => {
                const idx = [...prev]
                  .reverse()
                  .findIndex((t) => t.tool === data.tool && t.status === 'running')
                if (idx !== -1) {
                  const realIdx = prev.length - 1 - idx
                  const copy = [...prev]
                  copy[realIdx] = {
                    ...copy[realIdx],
                    status: 'error',
                    error: data.error,
                  }
                  return copy
                }
                return [
                  ...prev,
                  {
                    id: `${data.tool}-err-${prev.length}`,
                    tool: data.tool,
                    label: data.tool,
                    status: 'error',
                    error: data.error,
                  },
                ]
              })
            } else if (type === 'cart_updated' && data?.cart) {
              if (onCartUpdate) onCartUpdate(data.cart)
              setLivePreview(null)
              setHighValueNotice(null)
            } else if (type === 'order_preview' && data?.preview) {
              setLivePreview(data.preview)
            } else if (type === 'high_value_confirmation_required') {
              setHighValueNotice(data)
            } else if (type === 'order_placed' && data?.order) {
              setPlacedOrder(data.order)
              setLivePreview(null)
              setHighValueNotice(null)
              if (onRefreshCart) onRefreshCart()
            } else if (type === 'assistant_delta' && data?.delta) {
              setMessages((prev) => [
                ...prev,
                {
                  id: `temp-assistant-${Date.now()}`,
                  role: 'assistant',
                  content: data.delta,
                  created_at: new Date().toISOString(),
                },
              ])
            } else if (type === 'error') {
              setError(data?.message || 'Genie encountered an error.')
            }
          },
        })

        if (activeIdRef.current === targetId) {
          const detail = await getConversation(targetId)
          if (activeIdRef.current === targetId) {
            setMessages(detail.messages || [])
            setConvState(detail.state || null)
          }
          await syncConversations()
        }
      } catch (err) {
        if (err.name !== 'AbortError') {
          setError(err.message || 'Streaming connection interrupted.')
          if (onRefreshCart) await onRefreshCart()
          if (targetId && activeIdRef.current === targetId) {
            try {
              const detail = await getConversation(targetId)
              setMessages(detail.messages || [])
              setConvState(detail.state || null)
            } catch {
              // Ignore recovery fetch failure
            }
          }
        }
      } finally {
        abortRef.current = null
        setStreaming(false)
      }
    },
    [onCartUpdate, onRefreshCart, streaming, syncConversations],
  )

  return {
    conversations,
    activeConversationId,
    messages,
    convState,
    loadingList,
    loadingConv,
    streaming,
    liveTools,
    livePreview,
    highValueNotice,
    placedOrder,
    error,
    setError,
    selectConversation,
    startNewConversation,
    sendMessage,
    invalidatePreview,
  }
}
