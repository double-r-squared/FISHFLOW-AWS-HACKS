// In-process mock backend. Tracks per-request_id submission time so the poll
// endpoint can return 409 for the first ~MOCK_RUN_SECONDS and then 200 with
// a fixture afterwards. The fixture key is chosen via setMockFixture() —
// driven by the demo-controls strip on <ComposeView> when VITE_USE_MOCK=true.

import type {
  CarbonBlock,
  RequestResult,
  RunningResponse,
  UploadRequest,
  UploadResponse,
} from '../api/contract'
import type { PollResult } from '../api/client'
import {
  buildProgressForElapsed,
  CARBON_FIXTURES,
  FIXTURE_FAILED,
  FIXTURE_NOT_FISH_FRIENDLY,
  FIXTURE_SCAFFOLD_STATE,
  mergeCarbonIntoResult,
} from './fixtures'
import type { CarbonFixtureKey, FixtureKey } from './fixtures'

export type { CarbonFixtureKey, FixtureKey }

// How long to suppress the carbon block (simulates the pre-Router window
// where /_meta.json hasn't been written yet). Kept short so the State A
// "prominent routing card" demo moment is reachable in <30s.
const MOCK_CARBON_DELAY_SECONDS = 0.5
// How long after carbon appears before progress starts streaming (the
// "State A featured moment" window the spec calls out).
const MOCK_PROGRESS_DELAY_SECONDS = 3

// Short enough to demo in <30s; tests can override via setMockRunSeconds().
const DEFAULT_MOCK_RUN_SECONDS = 10

let mockRunSeconds = DEFAULT_MOCK_RUN_SECONDS
let activeFixture: FixtureKey = 'not_fish_friendly'
let activeCarbonFixture: CarbonFixtureKey = 'live'

interface MockRequestState {
  submittedAt: number
  fixture: FixtureKey
  carbonFixture: CarbonFixtureKey
}

const requests = new Map<string, MockRequestState>()

function uuidv4(): string {
  // Browser-native crypto.randomUUID() is fine for mock IDs.
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID()
  }
  // Fallback for old jsdom (vitest test env). Not cryptographically strong.
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    const v = c === 'x' ? r : (r & 0x3) | 0x8
    return v.toString(16)
  })
}

export function setMockFixture(key: FixtureKey): void {
  activeFixture = key
}

export function getMockFixture(): FixtureKey {
  return activeFixture
}

export function setMockCarbonFixture(key: CarbonFixtureKey): void {
  activeCarbonFixture = key
}

export function getMockCarbonFixture(): CarbonFixtureKey {
  return activeCarbonFixture
}

export function setMockRunSeconds(seconds: number): void {
  mockRunSeconds = seconds
}

export function resetMock(): void {
  mockRunSeconds = DEFAULT_MOCK_RUN_SECONDS
  activeFixture = 'not_fish_friendly'
  activeCarbonFixture = 'live'
  requests.clear()
}

export const mockBackend = {
  async postRequest(_body: UploadRequest): Promise<UploadResponse> {
    const requestId = uuidv4()
    requests.set(requestId, {
      submittedAt: Date.now(),
      fixture: activeFixture,
      carbonFixture: activeCarbonFixture,
    })
    // Mock presigned URLs are stable per-request_id — uploadToPresigned()
    // just no-ops, so the values only need to be parseable strings.
    return {
      request_id: requestId,
      stl_upload_url: `mock://presigned/${requestId}/sketch.stl`,
      input_json_upload_url: `mock://presigned/${requestId}/input.json`,
      result_url: `/requests/${requestId}/result`,
      expires_in_seconds: 900,
    }
  },

  async uploadToPresigned(
    _url: string,
    body: Blob,
    onProgress?: (loaded: number, total: number) => void,
  ): Promise<void> {
    // Simulate streaming the body in chunks so the UI's byte-progress bar
    // animates. 8 ticks over ~400ms (50ms per tick) — fast enough to feel
    // responsive but slow enough to see.
    const total = body.size || 1
    const chunks = 8
    for (let i = 1; i <= chunks; i++) {
      await new Promise((r) => setTimeout(r, 50))
      onProgress?.(Math.round((total * i) / chunks), total)
    }
  },

  async pollResult(requestId: string): Promise<PollResult> {
    const state = requests.get(requestId)
    if (!state) {
      return {
        state: 'error',
        status: 404,
        error: {
          error_code: 'UNKNOWN_REQUEST_ID',
          message: `No request found for id=${requestId}`,
        },
      }
    }

    const elapsedSeconds = (Date.now() - state.submittedAt) / 1000

    const carbon = CARBON_FIXTURES[state.carbonFixture]

    if (state.fixture === 'failed') {
      if (elapsedSeconds < mockRunSeconds) {
        return {
          state: 'running',
          running: buildRunning(elapsedSeconds, carbon),
        }
      }
      return {
        state: 'error',
        status: FIXTURE_FAILED.status,
        error: { ...FIXTURE_FAILED.error },
      }
    }

    if (elapsedSeconds < mockRunSeconds) {
      return {
        state: 'running',
        running: buildRunning(elapsedSeconds, carbon),
      }
    }

    const baseFixture =
      state.fixture === 'scaffold_state'
        ? FIXTURE_SCAFFOLD_STATE
        : FIXTURE_NOT_FISH_FRIENDLY
    const result: RequestResult = mergeCarbonIntoResult(
      { ...baseFixture, request_id: requestId },
      carbon,
    )
    return { state: 'done', result }
  },
}

// Builds the RunningResponse the mock returns inside the 409 sentinel.
// Stages the progressive disclosure subtask 15's UX needs:
//
//   t=0..0.5s  → progress: null, carbon: null  (both-null fallback)
//   t=0.5..3s  → progress: null, carbon: selected (State A: prominent routing)
//   t=3..30s   → progress: ProgressBlock advancing 6 steps; carbon selected
//                                          (State B: collapsed routing + step list)
//
// The carbon block reuses the active carbon fixture so the running-screen
// header and the result-screen card stay consistent across DemoControls
// selections (live / stale / mixed all flow through both screens).
function buildRunning(
  elapsedSeconds: number,
  carbonFixture: CarbonBlock,
): RunningResponse {
  const carbon = elapsedSeconds >= MOCK_CARBON_DELAY_SECONDS ? carbonFixture : null
  const progress =
    elapsedSeconds >= MOCK_PROGRESS_DELAY_SECONDS
      ? buildProgressForElapsed(elapsedSeconds - MOCK_PROGRESS_DELAY_SECONDS)
      : null
  return {
    error_code: 'PIPELINE_RUNNING',
    message: 'Pipeline still running',
    progress,
    carbon,
  }
}
