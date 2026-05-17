import type { ApiError } from '../api/contract'

interface Props {
  status: number
  error?: ApiError
  onReset: () => void
}

export function ErrorView({ status, error, onReset }: Props) {
  const { title, body } = framing(status, error)
  return (
    <div
      role="alert"
      className="mx-auto max-w-2xl bg-card border border-ink/10 shadow-sm rounded-lg p-8 space-y-4"
    >
      <div>
        <p className="text-[11px] uppercase tracking-[0.18em] font-semibold text-red-700">
          HTTP {status || 'network'}
        </p>
        <h2 className="text-2xl font-semibold tracking-tight text-ink mt-1">
          {title}
        </h2>
      </div>

      <p className="text-ink/80">{body}</p>

      {error && (
        <pre className="bg-card border border-ink/10 rounded p-3 text-xs text-ink overflow-x-auto whitespace-pre-wrap">
          {error.error_code}: {error.message}
        </pre>
      )}

      <div>
        <button
          onClick={onReset}
          className="rounded-md bg-accent hover:bg-accent-dark text-white px-4 py-2 text-sm font-medium transition-colors"
        >
          Start over
        </button>
      </div>
    </div>
  )
}

function framing(
  status: number,
  error?: ApiError,
): { title: string; body: string } {
  if (status === 400) {
    return {
      title: 'Submission rejected',
      body:
        'The species + life-stage combination is not supported, or the uploaded input.json failed schema validation. See details below.',
    }
  }
  if (status === 404) {
    return {
      title: 'Request not found',
      body:
        'The pipeline lost track of this request. It may have expired or been cleaned up.',
    }
  }
  if (status === 500) {
    return {
      title: 'Pipeline failed',
      body:
        error?.message ??
        'The pipeline failed during execution. Common causes: bad STL geometry, OpenFOAM divergence, LLM provider outage.',
    }
  }
  if (status === 0) {
    return {
      title: 'Network error',
      body: 'We could not reach the API. Check your connection and retry.',
    }
  }
  return {
    title: 'Something went wrong',
    body: error?.message ?? 'Unknown error.',
  }
}
