import { useCallback, useEffect, useRef, useState } from 'react'
import type { ApiError, RequestResult, RunningResponse } from './api/contract'
import {
  pollResult,
  postRequest,
  uploadToPresigned,
  USE_MOCK,
} from './api/client'
import { ComposeView, type ComposeSubmission } from './views/ComposeView'
import { UploadingView } from './views/UploadingView'
import { RunningView } from './views/RunningView'
import { ResultView } from './views/ResultView'
import { ErrorView } from './views/ErrorView'
import { LoginView } from './views/LoginView'
import { SignupView } from './views/SignupView'
import { VerifyEmailView } from './views/VerifyEmailView'
import { AuthProvider, useAuth } from './auth/AuthContext'

type AuthScreen =
  | { kind: 'login' }
  | { kind: 'signup' }
  | { kind: 'verify'; email: string }

type Stage =
  | { kind: 'compose' }
  | { kind: 'uploading'; requestId: string; inputJson: FileProgress; stl: FileProgress }
  | {
      kind: 'running'
      requestId: string
      startedAt: number
      elapsed: number
      running: RunningResponse | null
    }
  | { kind: 'result'; result: RequestResult }
  | { kind: 'error'; status: number; error?: ApiError }

interface FileProgress {
  loaded: number
  total: number
  done: boolean
  pending: boolean
}

const POLL_INTERVAL_MS = 3000

function AppInner() {
  const { session, signOut } = useAuth()
  const [authScreen, setAuthScreen] = useState<AuthScreen>({ kind: 'login' })
  const [stage, setStage] = useState<Stage>({ kind: 'compose' })
  const reset = useCallback(() => setStage({ kind: 'compose' }), [])

  // When auth is real (not USE_MOCK) and the session drops, snap the verdict
  // pipeline back to compose so a stale stage doesn't survive sign-out.
  useEffect(() => {
    if (!USE_MOCK && !session) {
      setStage({ kind: 'compose' })
    }
  }, [session])

  const authed = USE_MOCK || !!session

  // Stage-specific tickers / pollers. Use refs to keep latest stage accessible
  // without re-triggering effect cleanup on every elapsed-time tick.
  const stageRef = useRef(stage)
  stageRef.current = stage

  // ── Running stage: poll /result + tick elapsed counter ──
  const runningRequestId = stage.kind === 'running' ? stage.requestId : null
  const runningStartedAt = stage.kind === 'running' ? stage.startedAt : 0
  useEffect(() => {
    if (runningRequestId == null) return
    let cancelled = false

    const tick = window.setInterval(() => {
      const current = stageRef.current
      if (current.kind !== 'running') return
      setStage({
        ...current,
        elapsed: (Date.now() - runningStartedAt) / 1000,
      })
    }, 500)

    async function poll() {
      while (!cancelled) {
        const r = await pollResult(runningRequestId!)
        if (cancelled) return
        if (r.state === 'done') {
          setStage({ kind: 'result', result: r.result })
          return
        }
        if (r.state === 'error') {
          setStage({ kind: 'error', status: r.status, error: r.error })
          return
        }
        // 'running' — fold the latest RunningResponse into the stage so
        // <RunningView> can re-render against fresh progress + carbon.
        const latest = r.running ?? null
        // Temporary diagnostic: log shape of each poll so we can confirm
        // backend is emitting progress as expected. Open browser console
        // during a run to see one line per poll.
        // eslint-disable-next-line no-console
        console.log('[poll]', {
          carbon: latest?.carbon ? 'present' : 'null',
          progress: latest?.progress ? 'present' : 'null',
          current_step: latest?.progress?.current_step ?? null,
          step_index: latest?.progress?.step_index ?? null,
          steps_count: latest?.progress?.steps?.length ?? 0,
        })
        setStage((s) =>
          s.kind === 'running' ? { ...s, running: latest } : s,
        )
        await new Promise((res) => setTimeout(res, POLL_INTERVAL_MS))
      }
    }
    void poll()

    return () => {
      cancelled = true
      window.clearInterval(tick)
    }
  }, [runningRequestId, runningStartedAt])

  const handleSubmit = useCallback(async (sub: ComposeSubmission) => {
    try {
      const upload = await postRequest({
        species: sub.species,
        life_stage: sub.life_stage,
      })

      const inputBlob = new Blob([JSON.stringify(sub.input, null, 2)], {
        type: 'application/json',
      })

      const initialInput: FileProgress = {
        loaded: 0,
        total: inputBlob.size,
        done: false,
        pending: false,
      }
      const initialStl: FileProgress = {
        loaded: 0,
        total: sub.stl.size,
        done: false,
        pending: true,
      }
      setStage({
        kind: 'uploading',
        requestId: upload.request_id,
        inputJson: initialInput,
        stl: initialStl,
      })

      // input.json first (contract requires .stl arrives last — it's the trigger).
      await uploadToPresigned(
        upload.input_json_upload_url,
        inputBlob,
        (loaded, total) => {
          const current = stageRef.current
          if (current.kind !== 'uploading') return
          setStage({
            ...current,
            inputJson: { loaded, total, done: false, pending: false },
          })
        },
      )
      setStage((s) =>
        s.kind === 'uploading'
          ? {
              ...s,
              inputJson: {
                loaded: inputBlob.size,
                total: inputBlob.size,
                done: true,
                pending: false,
              },
              stl: { ...s.stl, pending: false },
            }
          : s,
      )

      // then sketch.stl — this is what wakes the Router Lambda.
      await uploadToPresigned(
        upload.stl_upload_url,
        sub.stl,
        (loaded, total) => {
          const current = stageRef.current
          if (current.kind !== 'uploading') return
          setStage({
            ...current,
            stl: { loaded, total, done: false, pending: false },
          })
        },
      )
      setStage((s) =>
        s.kind === 'uploading'
          ? {
              kind: 'running',
              requestId: s.requestId,
              startedAt: Date.now(),
              elapsed: 0,
              running: null,
            }
          : s,
      )
    } catch (e) {
      // Surface as the generic error state — postRequest / uploadToPresigned
      // raise HttpError which carries status + payload, but plain network
      // errors come through as 0.
      const err = e as { status?: number; payload?: ApiError; message: string }
      setStage({
        kind: 'error',
        status: typeof err.status === 'number' ? err.status : 0,
        error: err.payload ?? { error_code: 'UNKNOWN', message: err.message },
      })
    }
  }, [])

  return (
    <div className="min-h-screen p-6">
      <header className="mx-auto max-w-5xl mb-8 flex items-baseline justify-between border-b border-ink/10 pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-ink">
          Fish<span className="text-accent">Flow</span>
        </h1>
        <div className="flex items-baseline gap-4">
          <span className="text-[11px] text-quiet uppercase tracking-[0.18em]">
            Fish-passage evals in minutes
          </span>
          {session && (
            <>
              <span className="text-xs text-ink/70">{session.user.email}</span>
              <button
                type="button"
                onClick={signOut}
                className="text-xs text-accent hover:text-accent-dark font-medium"
              >
                Sign out
              </button>
            </>
          )}
        </div>
      </header>

      <main>
        {!authed && authScreen.kind === 'login' && (
          <LoginView
            onGoToSignup={() => setAuthScreen({ kind: 'signup' })}
            onNeedsVerification={(email) =>
              setAuthScreen({ kind: 'verify', email })
            }
          />
        )}
        {!authed && authScreen.kind === 'signup' && (
          <SignupView
            onGoToLogin={() => setAuthScreen({ kind: 'login' })}
            onSignupSuccess={(email) =>
              setAuthScreen({ kind: 'verify', email })
            }
          />
        )}
        {!authed && authScreen.kind === 'verify' && (
          <VerifyEmailView
            email={authScreen.email}
            onVerified={() => setAuthScreen({ kind: 'login' })}
            onGoToLogin={() => setAuthScreen({ kind: 'login' })}
          />
        )}

        {authed && stage.kind === 'compose' && (
          <ComposeView onSubmit={handleSubmit} />
        )}
        {authed && stage.kind === 'uploading' && (
          <UploadingView inputJson={stage.inputJson} stl={stage.stl} />
        )}
        {authed && stage.kind === 'running' && (
          <RunningView
            elapsedSeconds={stage.elapsed}
            running={stage.running}
          />
        )}
        {authed && stage.kind === 'result' && (
          <ResultView result={stage.result} onReset={reset} />
        )}
        {authed && stage.kind === 'error' && (
          <ErrorView
            status={stage.status}
            error={stage.error}
            onReset={reset}
          />
        )}
      </main>

      {authed && (
        <footer
          role="contentinfo"
          className="mx-auto max-w-5xl text-center text-xs text-quiet py-3"
        >
          Built with help from: my mom (civil engineer, USACE) and primary
          sources from NMFS-2023, USFWS-2024, Matica 2020, Bell 1991.
        </footer>
      )}
    </div>
  )
}

function App() {
  return (
    <AuthProvider>
      <AppInner />
    </AuthProvider>
  )
}

export default App
