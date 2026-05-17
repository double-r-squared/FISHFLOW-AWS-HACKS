import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { LoginView } from './LoginView'
import { AuthProvider } from '../auth/AuthContext'
import * as cognito from '../auth/cognito'

function renderLogin(opts?: {
  onGoToSignup?: () => void
  onNeedsVerification?: (email: string) => void
}) {
  const onGoToSignup = opts?.onGoToSignup ?? vi.fn()
  const onNeedsVerification = opts?.onNeedsVerification ?? vi.fn()
  render(
    <AuthProvider>
      <LoginView
        onGoToSignup={onGoToSignup}
        onNeedsVerification={onNeedsVerification}
      />
    </AuthProvider>,
  )
  return { onGoToSignup, onNeedsVerification }
}

describe('<LoginView>', () => {
  it('keeps Sign in disabled until email and password are filled', () => {
    renderLogin()
    const submit = screen.getByRole('button', { name: /sign in/i })
    expect(submit).toBeDisabled()
    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: 'a@b.co' },
    })
    expect(submit).toBeDisabled()
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'hunter22' },
    })
    expect(submit).toBeEnabled()
  })

  it('shows a friendly error on NotAuthorizedException', async () => {
    vi.spyOn(cognito, 'passwordAuth').mockRejectedValueOnce(
      new cognito.CognitoError('NotAuthorizedException', 'Incorrect credentials'),
    )
    renderLogin()
    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: 'a@b.co' },
    })
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'WrongPass1' },
    })
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }))
    await waitFor(() => {
      expect(
        screen.getByText(/incorrect email or password/i),
      ).toBeInTheDocument()
    })
  })

  it('routes to verification screen on UserNotConfirmedException', async () => {
    vi.spyOn(cognito, 'passwordAuth').mockRejectedValueOnce(
      new cognito.CognitoError('UserNotConfirmedException', 'not confirmed'),
    )
    const onNeedsVerification = vi.fn()
    renderLogin({ onNeedsVerification })
    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: 'unverified@b.co' },
    })
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'GoodPass1' },
    })
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }))
    await waitFor(() => {
      expect(onNeedsVerification).toHaveBeenCalledWith('unverified@b.co')
    })
  })
})
