import { useState } from 'react'
import { useAuth } from '../auth/AuthContext'
import { CognitoError } from '../auth/cognito'

interface Props {
  email: string
  onVerified: () => void
  onGoToLogin: () => void
}

const inputClass =
  'w-full rounded-md border border-ink/15 bg-card px-3 py-2 text-ink ' +
  'focus:outline-none focus:ring-2 focus:ring-accent/40 focus:border-accent/40'

export function VerifyEmailView({ email, onVerified, onGoToLogin }: Props) {
  const { confirm, resend } = useAuth()
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [resending, setResending] = useState(false)

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setError(null)
    setNotice(null)
    setBusy(true)
    try {
      await confirm(email, code.trim())
      onVerified()
    } catch (err) {
      const ce = err as CognitoError
      setError(framingForError(ce))
    } finally {
      setBusy(false)
    }
  }

  async function handleResend() {
    setError(null)
    setNotice(null)
    setResending(true)
    try {
      await resend(email)
      setNotice('A new code is on its way.')
    } catch (err) {
      const ce = err as CognitoError
      setError(ce.message || 'Could not resend the code.')
    } finally {
      setResending(false)
    }
  }

  return (
    <div className="min-h-[70vh] flex items-center justify-center">
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-md bg-card rounded-lg border border-ink/10 shadow-sm p-8 space-y-5"
      >
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-ink">
            Verify your email
          </h2>
          <p className="text-sm text-quiet mt-1.5">
            We sent a 6-digit code to{' '}
            <code className="bg-ink/5 px-1 rounded">{email}</code>.
          </p>
        </div>

        <div>
          <label
            htmlFor="verify-code"
            className="block text-sm font-medium text-ink"
          >
            Verification code
          </label>
          <input
            id="verify-code"
            type="text"
            inputMode="numeric"
            autoComplete="one-time-code"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            required
            className={`${inputClass} mt-1.5 tracking-widest`}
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
        {notice && (
          <p className="text-sm text-emerald-800 bg-emerald-50 border border-emerald-200 rounded px-3 py-2">
            {notice}
          </p>
        )}

        <button
          type="submit"
          disabled={busy || code.length === 0}
          className="w-full rounded-md bg-accent hover:bg-accent-dark disabled:bg-quiet/25 disabled:text-quiet text-white font-medium py-3 tracking-wide transition-colors"
        >
          {busy ? 'Verifying...' : 'Verify email'}
        </button>

        <div className="flex items-center justify-between text-sm">
          <button
            type="button"
            onClick={handleResend}
            disabled={resending}
            className="text-accent hover:text-accent-dark font-medium disabled:text-quiet"
          >
            {resending ? 'Resending...' : 'Resend code'}
          </button>
          <button
            type="button"
            onClick={onGoToLogin}
            className="text-quiet hover:text-ink"
          >
            Back to sign in
          </button>
        </div>
      </form>
    </div>
  )
}

function framingForError(err: CognitoError): string {
  switch (err.code) {
    case 'CodeMismatchException':
      return 'That code is incorrect.'
    case 'ExpiredCodeException':
      return 'That code has expired. Ask for a new one.'
    case 'LimitExceededException':
      return 'Too many attempts. Wait a moment and try again.'
    default:
      return err.message || 'Verification failed.'
  }
}
