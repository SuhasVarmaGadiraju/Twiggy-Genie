import {
  ClipboardList,
  LogOut,
  MessageSquarePlus,
  Sparkles,
  UserCircle,
  X,
} from 'lucide-react'
import { NavLink } from 'react-router-dom'

export default function Sidebar({
  user,
  profile,
  conversations = [],
  activeConversationId,
  onSelectConversation,
  onNewConversation,
  onLogout,
  open,
  onClose,
}) {
  const navLinkClass = ({ isActive }) =>
    `flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-medium transition ${
      isActive
        ? 'bg-orange-50 text-orange-700'
        : 'text-stone-600 hover:bg-[#F5F0E8] hover:text-stone-900'
    }`

  return (
    <>
      {open && (
        <div
          className="fixed inset-0 z-30 bg-stone-900/30 lg:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-[#E7E0D6] bg-white transition-transform lg:static lg:translate-x-0 ${
          open ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between border-b border-[#E7E0D6] px-4 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-orange-600 text-white">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm font-semibold tracking-tight text-stone-900">
                Twiggy Genie
              </p>
              <p className="text-xs text-stone-500">AI Food Assistant</p>
            </div>
          </div>
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              aria-label="Close navigation"
              className="rounded-lg p-1.5 text-stone-500 hover:bg-stone-100 lg:hidden"
            >
              <X className="h-5 w-5" />
            </button>
          )}
        </div>

        <div className="p-3">
          {onNewConversation && (
            <button
              type="button"
              onClick={() => {
                onNewConversation()
                if (onClose) onClose()
              }}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-orange-600 px-3.5 py-2.5 text-sm font-medium text-white transition hover:bg-orange-700"
            >
              <MessageSquarePlus className="h-4 w-4" />
              New conversation
            </button>
          )}
        </div>

        <nav className="space-y-1 px-3 pb-3" aria-label="Primary navigation">
          <NavLink to="/" end className={navLinkClass} onClick={onClose}>
            <Sparkles className="h-4 w-4" />
            Genie Chat
          </NavLink>
          <NavLink to="/orders" className={navLinkClass} onClick={onClose}>
            <ClipboardList className="h-4 w-4" />
            Orders
          </NavLink>
          <NavLink to="/profile" className={navLinkClass} onClick={onClose}>
            <UserCircle className="h-4 w-4" />
            Profile &amp; Guardrails
          </NavLink>
        </nav>

        {onSelectConversation && (
          <div className="flex-1 overflow-y-auto border-t border-[#E7E0D6] px-3 py-3">
            <p className="mb-2 px-2 text-xs font-semibold tracking-wider text-stone-400 uppercase">
              Conversations
            </p>
            {conversations.length === 0 ? (
              <p className="px-2 text-xs text-stone-500">
                No conversations yet. Start by asking Genie for a meal!
              </p>
            ) : (
              <ul className="space-y-1">
                {conversations.map((conv) => {
                  const isActive = conv.id === activeConversationId
                  return (
                    <li key={conv.id}>
                      <button
                        type="button"
                        onClick={() => {
                          onSelectConversation(conv.id)
                          if (onClose) onClose()
                        }}
                        className={`w-full truncate rounded-xl px-3 py-2 text-left text-sm transition ${
                          isActive
                            ? 'bg-orange-50 font-medium text-orange-800'
                            : 'text-stone-700 hover:bg-[#F5F0E8]'
                        }`}
                        title={conv.title || 'New conversation'}
                      >
                        {conv.title || 'New conversation'}
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        )}

        <div className="mt-auto border-t border-[#E7E0D6] p-3">
          <div className="mb-2 rounded-xl bg-[#FAF7F2] px-3 py-2.5">
            <p className="truncate text-sm font-medium text-stone-900">
              {user?.name || 'Customer'}
            </p>
            <p className="truncate text-xs text-stone-500">
              {profile?.city ? `${profile.city} · ${profile.diet}` : user?.email}
            </p>
          </div>
          <button
            type="button"
            onClick={onLogout}
            className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm font-medium text-stone-600 transition hover:bg-red-50 hover:text-red-700"
          >
            <LogOut className="h-4 w-4" />
            Log out
          </button>
        </div>
      </aside>
    </>
  )
}
