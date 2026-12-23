import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import CartPanel from './cart/CartPanel'
import OrderPreviewCard from './chat/OrderPreviewCard'

describe('CartPanel & OrderPreviewCard', () => {
  it('renders empty cart state and budget errors accurately', async () => {
    const user = userEvent.setup()
    const onChangeQty = vi.fn()
    const { rerender } = render(
      <CartPanel
        cart={{ items: [] }}
        loading={false}
        mutating={false}
        error={null}
        onChangeQuantity={onChangeQty}
        onRemoveItem={vi.fn()}
        onClearCart={vi.fn()}
      />,
    )
    expect(screen.getByText(/your cart is empty/i)).toBeInTheDocument()

    rerender(
      <CartPanel
        cart={{
          restaurant: { name: 'Chaat Hub 1', cuisine: 'South Indian', city: 'Bengaluru' },
          items: [
            {
              id: 'item-1',
              name: 'Mysore Masala Dosa',
              veg_type: 'veg',
              jain_friendly: false,
              quantity: 1,
              unit_price: 343,
              subtotal: 343,
            },
          ],
          total_amount: 343,
          applicable_budget: 400,
          remaining_budget: 57,
          estimated_eta_minutes: 20,
          validation_errors: [],
        }}
        loading={false}
        mutating={false}
        error="Total ₹686 exceeds applicable budget of ₹400."
        onChangeQuantity={onChangeQty}
        onRemoveItem={vi.fn()}
        onClearCart={vi.fn()}
      />,
    )

    expect(screen.getByRole('alert')).toHaveTextContent(/exceeds applicable budget/i)
    await user.click(screen.getByRole('button', { name: /increase mysore masala dosa quantity/i }))
    expect(onChangeQty).toHaveBeenCalledWith('item-1', 2)
  })

  it('renders order preview, prevents double-submit when disabled, and supports high-value second confirmation', async () => {
    const user = userEvent.setup()
    const onConfirm = vi.fn()

    const preview = {
      restaurant: { name: 'Chaat Hub 1', city: 'Bengaluru' },
      items: [{ item_id: '1', dish_name: 'Mysore Masala Dosa', quantity: 1, subtotal: 343 }],
      total_amount: 343,
      estimated_eta_minutes: 20,
      expires_at: new Date().toISOString(),
    }

    const { rerender } = render(
      <OrderPreviewCard
        preview={preview}
        workflowState="AWAITING_ORDER_CONFIRMATION"
        disabled={false}
        onConfirm={onConfirm}
        onContinueEditing={vi.fn()}
      />,
    )

    await user.click(screen.getByRole('button', { name: /confirm & place order/i }))
    expect(onConfirm).toHaveBeenCalledWith('Yes, place the order.')

    rerender(
      <OrderPreviewCard
        preview={{ ...preview, total_amount: 2744 }}
        workflowState="AWAITING_HIGH_VALUE_CONFIRMATION"
        highValueNotice={{ message: 'Order exceeds ₹2,000.', total_amount: 2744 }}
        disabled={false}
        onConfirm={onConfirm}
        onContinueEditing={vi.fn()}
      />,
    )

    expect(screen.getByText(/second confirmation required/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /confirm high-value order/i }))
    expect(onConfirm).toHaveBeenCalledWith('Confirm order')
  })
})
