import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { SignupView } from './SignupView'
import { AuthProvider } from '../auth/AuthContext'
import * as cognito from '../auth/cognito'

function renderSignup(opts?: {
  onGoToLogin?: () => void
  onSignupSuccess?: (email: string) => void
}) {
  const onGoToLogin = opts?.onGoToLogin ?? vi.fn()
  const onSignupSuccess = opts?.onSignupSuccess ?? vi.fn()
  render(
    <AuthProvider>
      <SignupView
        onGoToLogin={onGoToLogin}
        onSignupSuccess={onSignupSuccess}
      />
    </AuthProvider>,
  )
  return { onGoToLogin, onSignupSuccess }
}

describe('<SignupView>', () => {
  it('keeps Create account disabled until the password policy is satisfied', () => {
    renderSignup()
    const submit = screen.getByRole('button', { name: /create account/i })
    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: 'new@b.co' },
    })
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'short' },
    })
    expect(submit).toBeDisabled()

    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'StrongPass1' },
    })
    expect(submit).toBeEnabled()
  })

  it('calls onSignupSuccess(email) after a successful sign-up', async () => {
    vi.spyOn(cognito, 'signUp').mockResolvedValueOnce(undefined)
    const onSignupSuccess = vi.fn()
    renderSignup({ onSignupSuccess })

    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: 'new@b.co' },
    })
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'StrongPass1' },
    })
    fireEvent.click(screen.getByRole('button', { name: /create account/i }))

    await waitFor(() => {
      expect(onSignupSuccess).toHaveBeenCalledWith('new@b.co')
    })
  })

  it('surfaces UsernameExistsException as a friendly message', async () => {
    vi.spyOn(cognito, 'signUp').mockRejectedValueOnce(
      new cognito.CognitoError('UsernameExistsException', 'taken'),
    )
    renderSignup()
    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: 'taken@b.co' },
    })
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'StrongPass1' },
    })
    fireEvent.click(screen.getByRole('button', { name: /create account/i }))
    await waitFor(() => {
      expect(
        screen.getByText(/account already exists/i),
      ).toBeInTheDocument()
    })
  })
})
