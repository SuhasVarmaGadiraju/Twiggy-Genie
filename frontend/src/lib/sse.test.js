import { describe, expect, it, vi } from 'vitest'
import { streamSseRequest } from './sse'

function makeChunkStream(chunks) {
  const encoder = new TextEncoder()
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk))
      }
      controller.close()
    },
  })
}

describe('streamSseRequest', () => {
  it('parses events split across chunks and multiple events in one chunk', async () => {
    const events = []
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        body: makeChunkStream([
          'event: message_start\ndata: {"conversation_id":"c1"}\n\nevent: tool_call_',
          'started\ndata: {"tool":"search_restaurants"}\n\nevent: message_done\ndata: {"ok":true}\n\n',
        ]),
      }),
    )

    await streamSseRequest('http://127.0.0.1:8000/api/chat/conversations/c1/stream', {
      method: 'POST',
      onEvent: (ev) => events.push(ev),
    })

    expect(events).toEqual([
      { type: 'message_start', data: { conversation_id: 'c1' } },
      { type: 'tool_call_started', data: { tool: 'search_restaurants' } },
      { type: 'message_done', data: { ok: true } },
    ])
    vi.unstubAllGlobals()
  })

  it('triggers onUnauthorized and throws on 401', async () => {
    const onUnauthorized = vi.fn()
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
      }),
    )

    await expect(
      streamSseRequest('http://127.0.0.1:8000/api/orders/1/stream', {
        onUnauthorized,
      }),
    ).rejects.toThrow(/expired/i)
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
    vi.unstubAllGlobals()
  })
})
