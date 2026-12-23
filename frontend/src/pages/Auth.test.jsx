import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import { AuthContext } from '../context/AuthContext'

function renderWithAuth(authValue, initialPath = '/login') {
  return render(
    <AuthContext.Provider value={authValue}>
      <MemoryRouter initialEntries={[initialPath]}>
        <AppRoutes />
      </MemoryRouter>
    </AuthContext.Provider>,
  )
}

describe('Authentication & ProtectedRoutes', () => {
  it('redirects unauthenticated users to /login', () => {
    renderWithAuth(
      {
        user: null,
        profile: null,
        loading: false,
        isAuthenticated: false,
        login: vi.fn(),
        register: vi.fn(),
        logout: vi.fn(),
        refreshProfile: vi.fn(),
      },
      '/',
    )
    expect(screen.getByRole('heading', { name: /sign in to twiggy genie/i })).toBeInTheDocument()
  })

  it('validates empty login form and displays backend invalid credential errors', async () => {
    const user = userEvent.setup()
    const loginMock = vi.fn().mockRejectedValue(new Error('Invalid email or password.'))

    renderWithAuth({
      user: null,
      profile: null,
      loading: false,
      isAuthenticated: false,
      login: loginMock,
      register: vi.fn(),
      logout: vi.fn(),
      refreshProfile: vi.fn(),
    })

    await user.click(screen.getByRole('button', { name: /sign in/i }))
    expect(screen.getByRole('alert')).toHaveTextContent(/enter your email and password/i)

    await user.type(screen.getByLabelText(/email/i), 'test@example.com')
    await user.type(screen.getByLabelText(/^password$/i), 'WrongPass1')
    await user.click(screen.getByRole('button', { name: /sign in/i }))

    expect(loginMock).toHaveBeenCalledWith({
      email: 'test@example.com',
      password: 'WrongPass1',
    })
    expect(await screen.findByRole('alert')).toHaveTextContent(/invalid email or password/i)
  })
})
