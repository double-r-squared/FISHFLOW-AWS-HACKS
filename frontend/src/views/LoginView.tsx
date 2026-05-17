import { useState } from 'react'
import { useAuth } from '../auth/AuthContext'
import { CognitoError } from '../auth/cognito'

interface Props {
  onGoToSignup: () => void
  onNeedsVerification: (email: string) => void
}

const inputClass =
  'w-full rounded-md border border-ink/15 bg-card px-3 py-2 text-ink ' +
  'focus:outline-none focus:ring-2 focus:ring-accent/40 focus:border-accent/40'

export function LoginView({ onGoToSignup, onNeedsVerification }: Props) {
  const { signIn } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      await signIn(email, password)
    } catch (err) {
      const ce = err as CognitoError
      if (ce.code === 'UserNotConfirmedException') {
        onNeedsVerification(email)
        return
      }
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
          Sign in
        </h2>

        <div>
          <label
            htmlFor="email"
            className="block text-sm font-medium text-ink"
          >
            Email
          </label>
          <input
            id="email"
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
            htmlFor="password"
            className="block text-sm font-medium text-ink"
          >
            Password
          </label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            className={`${inputClass} mt-1.5`}
          />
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
          disabled={busy || !email || !password}
          className="w-full rounded-md bg-accent hover:bg-accent-dark disabled:bg-quiet/25 disabled:text-quiet text-white font-medium py-3 tracking-wide transition-colors"
        >
          {busy ? 'Signing in...' : 'Sign in'}
        </button>

        <p className="text-sm text-quiet text-center">
          No account yet?{' '}
          <button
            type="button"
            onClick={onGoToSignup}
            className="text-accent hover:text-accent-dark font-medium"
          >
            Create one
          </button>
        </p>
      </form>
    </div>
  )
}

function framingForError(err: CognitoError): string {
  switch (err.code) {
    case 'NotAuthorizedException':
      return 'Incorrect email or password.'
    case 'UserNotFoundException':
      return 'No account found for that email.'
    case 'TooManyRequestsException':
    case 'LimitExceededException':
      return 'Too many sign-in attempts. Wait a minute and try again.'
    default:
      return err.message || 'Sign-in failed. Please try again.'
  }
}
