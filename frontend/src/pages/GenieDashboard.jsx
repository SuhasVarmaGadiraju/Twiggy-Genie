import { Menu, ShoppingBag, X } from 'lucide-react'
import { useState } from 'react'
import CartPanel from '../components/cart/CartPanel'
import ChatPanel from '../components/chat/ChatPanel'
import Sidebar from '../components/layout/Sidebar'
import { useAuth } from '../hooks/useAuth'
import { useCart } from '../hooks/useCart'
import { useChat } from '../hooks/useChat'

export default function GenieDashboard() {
  const { user, profile, isAuthenticated, logout } = useAuth()
  const [navOpen, setNavOpen] = useState(false)
  const [cartDrawerOpen, setCartDrawerOpen] = useState(false)

  const {
    cart,
    setCart,
    loading: cartLoading,
    mutating: cartMutating,
    error: cartError,
    setError: setCartError,
    refreshCart,
    changeQuantity,
    removeItem,
    emptyCart,
  } = useCart(isAuthenticated)

  const {
    conversations,
    activeConversationId,
    messages,
    convState,
    loadingConv,
    streaming,
    liveTools,
    livePreview,
    highValueNotice,
    placedOrder,
    error: chatError,
    setError: setChatError,
    selectConversation,
    startNewConversation,
    sendMessage,
    invalidatePreview,
  } = useChat({
    isAuthenticated,
    onCartUpdate: setCart,
    onRefreshCart: refreshCart,
  })

  const itemCount = (cart?.items || []).reduce((sum, item) => sum + item.quantity, 0)

  const handleManualQuantityChange = async (itemId, nextQty) => {
    const res = await changeQuantity(itemId, nextQty)
    if (res.ok) invalidatePreview()
  }

  const handleManualRemove = async (itemId) => {
    const res = await removeItem(itemId)
    if (res.ok) invalidatePreview()
  }

  const handleManualClear = async () => {
    const res = await emptyCart()
    if (res.ok) invalidatePreview()
  }

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[#FAF7F2] lg:flex-row">
      {/* Mobile / Tablet top bar */}
      <div className="flex items-center justify-between border-b border-[#E7E0D6] bg-white px-4 py-3 lg:hidden">
        <button
          type="button"
          onClick={() => setNavOpen(true)}
          aria-label="Open navigation"
          className="rounded-lg p-1.5 text-stone-700 hover:bg-stone-100"
        >
          <Menu className="h-5 w-5" />
        </button>
        <span className="text-sm font-semibold text-stone-900">Twiggy Genie</span>
        <button
          type="button"
          onClick={() => setCartDrawerOpen(true)}
          aria-label="Open cart"
          className="relative rounded-lg p-1.5 text-stone-700 hover:bg-stone-100"
        >
          <ShoppingBag className="h-5 w-5" />
          {itemCount > 0 && (
            <span className="absolute -top-0.5 -right-0.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-orange-600 px-1 text-[10px] font-semibold text-white">
              {itemCount}
            </span>
          )}
        </button>
      </div>

      <Sidebar
        user={user}
        profile={profile}
        conversations={conversations}
        activeConversationId={activeConversationId}
        onSelectConversation={selectConversation}
        onNewConversation={startNewConversation}
        onLogout={logout}
        open={navOpen}
        onClose={() => setNavOpen(false)}
      />

      <main className="flex min-h-0 min-w-0 flex-1">
        <ChatPanel
          profile={profile}
          messages={messages}
          convState={convState}
          loadingConv={loadingConv}
          streaming={streaming}
          liveTools={liveTools}
          livePreview={livePreview}
          highValueNotice={highValueNotice}
          placedOrder={placedOrder}
          error={chatError}
          onDismissError={() => setChatError(null)}
          onSendMessage={sendMessage}
          onInvalidatePreview={invalidatePreview}
        />
      </main>

      {/* Desktop Right Cart Panel */}
      <div className="hidden w-80 shrink-0 lg:block xl:w-96">
        <CartPanel
          cart={cart}
          loading={cartLoading}
          mutating={cartMutating}
          error={cartError}
          onDismissError={() => setCartError(null)}
          onChangeQuantity={handleManualQuantityChange}
          onRemoveItem={handleManualRemove}
          onClearCart={handleManualClear}
          onRequestPreview={() => sendMessage('Please preview my order.')}
          disablePreviewAction={streaming}
        />
      </div>

      {/* Mobile / Tablet Cart Drawer */}
      {cartDrawerOpen && (
        <div className="fixed inset-0 z-50 flex justify-end bg-stone-900/35 lg:hidden">
          <div className="relative flex h-full w-full max-w-sm flex-col bg-white shadow-lg">
            <button
              type="button"
              onClick={() => setCartDrawerOpen(false)}
              aria-label="Close cart"
              className="absolute top-3 right-3 z-10 rounded-lg p-1.5 text-stone-500 hover:bg-stone-100"
            >
              <X className="h-5 w-5" />
            </button>
            <CartPanel
              cart={cart}
              loading={cartLoading}
              mutating={cartMutating}
              error={cartError}
              onDismissError={() => setCartError(null)}
              onChangeQuantity={handleManualQuantityChange}
              onRemoveItem={handleManualRemove}
              onClearCart={handleManualClear}
              onRequestPreview={() => {
                setCartDrawerOpen(false)
                sendMessage('Please preview my order.')
              }}
              disablePreviewAction={streaming}
            />
          </div>
        </div>
      )}
    </div>
  )
}
