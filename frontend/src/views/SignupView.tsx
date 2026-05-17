import { useState } from 'react'
import { useAuth } from '../auth/AuthContext'
import { CognitoError } from '../auth/cognito'

interface Props {
  onGoToLogin: () => void
  onSignupSuccess: (email: string) => void
}

const inputClass =
  'w-full rounded-md border border-ink/15 bg-card px-3 py-2 text-ink ' +
  'focus:outline-none focus:ring-2 focus:ring-accent/40 focus:border-accent/40'

// Pool policy from subtask 20: min 8 chars, upper + lower + digit.
function passwordOk(p: string): boolean {
  return (
    p.length >= 8 &&
    /[a-z]/.test(p) &&
    /[A-Z]/.test(p) &&
    /\d/.test(p)
  )
}

export function SignupView({ onGoToLogin, onSignupSuccess }: Props) {
  const { signUp } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const pwdValid = passwordOk(password)
  const canSubmit = !!email && pwdValid && !busy

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      await signUp(email, password)
      onSignupSuccess(email)
    } catch (err) {
      const ce = err as CognitoError
      setError(framingForError(ce))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="min-h-[70vh] flex items-center justify-center">
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-md bg-card rounded-lg border border-ink/10 shadow-sm p-8 space-y-5"
      >
        <h2 className="text-xl font-semibold tracking-tight text-ink">
          Create an account
        </h2>

        <div>
          <label
            htmlFor="signup-email"
            className="block text-sm font-medium text-ink"
          >
            Email
          </label>
          <input
            id="signup-email"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            className={`${inputClass} mt-1.5`}
          />
        </div>

        <div>
          <label
            htmlFor="signup-password"
            className="block text-sm font-medium text-ink"
          >
            Password
          </label>
          <input
            id="signup-password"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            className={`${inputClass} mt-1.5`}
          />
          <p
            className={
              'text-xs mt-1.5 ' +
              (password.length === 0
                ? 'text-quiet'
                : pwdValid
                  ? 'text-emerald-700'
                  : 'text-quiet')
            }
          >
            At least 8 characters with an uppercase letter, a lowercase letter,
            and a digit.
          </p>
        </div>

        {error && (
          <p
            role="alert"
            className="text-sm text-red-700 bg-red-50 border border-red-200 rounded px-3 py-2"
          >
            {error}
          </p>
        )}

        <button
          type="submit"
          disabled={!canSubmit}
          className="w-full rounded-md bg-accent hover:bg-accent-dark disabled:bg-quiet/25 disabled:text-quiet text-white font-medium py-3 tracking-wide transition-colors"
        >
          {busy ? 'Creating...' : 'Create account'}
        </button>

        <p className="text-sm text-quiet text-center">
          Already have one?{' '}
          <button
            type="button"
            onClick={onGoToLogin}
            className="text-accent hover:text-accent-dark font-medium"
          >
            Sign in
          </button>
        </p>
      </form>
    </div>
  )
}

function framingForError(err: CognitoError): string {
  switch (err.code) {
    case 'UsernameExistsException':
      return 'An account already exists for that email.'
    case 'InvalidPasswordException':
      return err.message
    case 'InvalidParameterException':
      return err.message
    default:
      return err.message || 'Signup failed. Please try again.'
  }
}
