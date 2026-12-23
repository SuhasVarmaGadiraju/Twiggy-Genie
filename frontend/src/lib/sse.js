/**
 * Reusable fetch-based Server-Sent Events (SSE) parser supporting
 * Authorization headers, AbortController, chunked frames, and multiple events per chunk.
 */
export async function streamSseRequest(
  url,
  { method = 'GET', headers = {}, body, signal, onEvent, onUnauthorized } = {},
) {
  const response = await fetch(url, {
    method,
    headers: {
      Accept: 'text/event-stream',
      ...headers,
    },
    body,
    signal,
  })

  if (response.status === 401) {
    if (onUnauthorized) onUnauthorized()
    throw new Error('Your session has expired. Please log in again.')
  }

  if (!response.ok) {
    let message = `Request failed with status ${response.status}`
    try {
      const data = await response.json()
      message =
        data?.error?.message ||
        data?.detail?.message ||
        (typeof data?.detail === 'string' ? data.detail : message)
    } catch {
      // Ignore non-JSON error body
    }
    throw new Error(message)
  }

  if (!response.body) {
    throw new Error('Streaming response body is unavailable.')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  const processBlock = (rawBlock) => {
    const lines = rawBlock.split(/\r?\n/)
    let eventType = 'message'
    const dataLines = []

    for (const line of lines) {
      if (!line || line.startsWith(':')) continue
      if (line.startsWith('event:')) {
        eventType = line.slice(6).trim()
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trimStart())
      }
    }

    if (dataLines.length === 0) return
    const rawData = dataLines.join('\n')
    let parsedData = rawData
    try {
      parsedData = JSON.parse(rawData)
    } catch {
      // Keep raw string if not JSON
    }
    if (onEvent) {
      onEvent({ type: eventType, data: parsedData })
    }
  }

  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const blocks = buffer.split(/\r?\n\r?\n/)
      buffer = blocks.pop() ?? ''

      for (const block of blocks) {
        if (block.trim()) {
          processBlock(block)
        }
      }
    }

    buffer += decoder.decode()
    if (buffer.trim()) {
      processBlock(buffer)
    }
  } finally {
    reader.releaseLock()
  }
}
