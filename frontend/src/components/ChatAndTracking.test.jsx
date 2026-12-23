import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import ChatPanel from './chat/ChatPanel'
import SafeMarkdown from './chat/SafeMarkdown'
import OrderTimeline from './orders/OrderTimeline'

describe('ChatPanel & OrderTimeline', () => {
  it('submits starter prompt, renders readable tool trace, and disables duplicate send while streaming', async () => {
    const user = userEvent.setup()
    const onSend = vi.fn()

    const { rerender } = render(
      <MemoryRouter>
        <ChatPanel
          profile={{ city: 'Bengaluru', diet: 'veg', allergens: ['peanut'], budget: 300 }}
          messages={[]}
          convState={{ workflow_state: 'IDLE' }}
          loadingConv={false}
          streaming={false}
          liveTools={[]}
          onSendMessage={onSend}
          onInvalidatePreview={vi.fn()}
        />
      </MemoryRouter>,
    )

    await user.click(screen.getByRole('button', { name: /order spicy vegetarian food/i }))
    expect(onSend).toHaveBeenCalledWith('Order spicy vegetarian food under ₹300, no peanuts.')

    rerender(
      <MemoryRouter>
        <ChatPanel
          profile={{ city: 'Bengaluru', diet: 'veg', allergens: ['peanut'], budget: 300 }}
          messages={[
            {
              id: 'm1',
              role: 'assistant',
              content: 'I found Veg Manchurian for ₹228.',
              tool_metadata: [{ tool: 'search_restaurants', duration_ms: 42, is_error: false }],
            },
          ]}
          convState={{ workflow_state: 'DISCOVERING' }}
          loadingConv={false}
          streaming={true}
          liveTools={[{ id: 't1', tool: 'add_to_cart', status: 'running' }]}
          onSendMessage={onSend}
          onInvalidatePreview={vi.fn()}
        />
      </MemoryRouter>,
    )

    expect(screen.getByRole('button', { name: /send message/i })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: /tools used \(1\)/i }))
    expect(screen.getByText(/finding suitable restaurants/i)).toBeInTheDocument()
  })

  it('renders order lifecycle stages and cancelled terminal state', () => {
    const { rerender } = render(
      <OrderTimeline
        status="PREPARING"
        statusHistory={[
          { status: 'PLACED', recorded_at: '2026-12-23T12:00:00Z' },
          { status: 'ACCEPTED', recorded_at: '2026-12-23T12:00:05Z' },
          { status: 'PREPARING', recorded_at: '2026-12-23T12:00:10Z' },
        ]}
      />,
    )
    expect(screen.getByText('Preparing')).toBeInTheDocument()
    expect(screen.getByText('Delivered')).toBeInTheDocument()

    rerender(
      <OrderTimeline
        status="CANCELLED"
        statusHistory={[{ status: 'CANCELLED', recorded_at: '2026-12-23T12:01:00Z' }]}
      />,
    )
    expect(screen.getByText('Order Cancelled')).toBeInTheDocument()
  })

  it('renders Markdown bold, bullet lists, and paragraphs safely without raw HTML injection', () => {
    const { container } = render(
      <SafeMarkdown
        content={'Here are **great** options:\n- **Idli Sambar** (`D0011`)\n- **Masala Dosa**\n\n<script>alert("xss")</script>'}
      />,
    )
    expect(screen.getByText('great').tagName).toBe('STRONG')
    expect(screen.getByText('Idli Sambar').tagName).toBe('STRONG')
    expect(screen.getByText('D0011').tagName).toBe('CODE')
    expect(container.querySelectorAll('li')).toHaveLength(2)
    expect(container.querySelector('script')).toBeNull()
    expect(screen.getByText(/<script>alert\("xss"\)<\/script>/)).toBeInTheDocument()
  })
})
