// HTTP client for the FishFlow API.
//
// Two modes:
//   - VITE_USE_MOCK=true  → routes every call through src/mocks/server.ts
//   - VITE_USE_MOCK=false → routes through fetch() against VITE_API_BASE_URL
//
// The mock-vs-real switch is the only thing that needs to flip when subtask
// 08 lands real handlers. Components do not import the mock module directly.

import type {
  ApiError,
  RequestResult,
  RunningResponse,
  UploadRequest,
  UploadResponse,
} from './contract'
import { mockBackend } from '../mocks/server'

export const USE_MOCK = import.meta.env.VITE_USE_MOCK !== 'false'
const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''

// ── Auth hookup ────────────────────────────────────────────────────────────
//
// AuthContext registers callbacks here so the client can attach
// `Authorization: Bearer <id_token>` to authed endpoints and surface 401s
// back to the auth layer (which drops the session and routes to login).
//
// We invert the dependency rather than importing AuthContext here, because
// importing React state from a plain TS module would couple the API client to
// React's render lifecycle.

type TokenGetter = () => string | null
type UnauthorizedHandler = () => void

let tokenGetter: TokenGetter | null = null
let onUnauthorized: UnauthorizedHandler | null = null

export function setAuthTokenGetter(getter: TokenGetter | null): void {
  tokenGetter = getter
}

export function setOnUnauthorized(handler: UnauthorizedHandler | null): void {
  onUnauthorized = handler
}

function authHeader(): Record<string, string> {
  if (USE_MOCK || !tokenGetter) return {}
  const token = tokenGetter()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

function handle401(status: number): void {
  if (status === 401 && onUnauthorized) onUnauthorized()
}

export class HttpError extends Error {
  status: number
  payload: ApiError | { message: string } | undefined

  constructor(
    status: number,
    payload: ApiError | { message: string } | undefined,
  ) {
    super(payload?.message ?? `HTTP ${status}`)
    this.status = status
    this.payload = payload
  }
}

async function readJson<T>(res: Response): Promise<T> {
  const text = await res.text()
  if (!text) return undefined as unknown as T
  return JSON.parse(text) as T
}

async function fetchJson<T>(
  method: 'GET' | 'POST',
  path: string,
  body?: unknown,
): Promise<T> {
  const headers: Record<string, string> = { ...authHeader() }
  if (body) headers['content-type'] = 'application/json'
  const res = await fetch(`${API_BASE_URL}${path}`, {
    method,
    headers: Object.keys(headers).length ? headers : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) {
    handle401(res.status)
    const payload = await readJson<ApiError>(res).catch(() => undefined)
    throw new HttpError(res.status, payload)
  }
  return readJson<T>(res)
}

// ── Endpoints ──────────────────────────────────────────────────────────────

export async function postRequest(
  body: UploadRequest,
): Promise<UploadResponse> {
  if (USE_MOCK) return mockBackend.postRequest(body)
  return fetchJson<UploadResponse>('POST', '/requests', body)
}

// Upload arbitrary bytes to a presigned PUT URL. The presigned URL is
// scoped to a specific S3 key + content-type, so we send the raw body.
// onProgress emits bytes-uploaded for the byte-progress bar in <UploadingView>.
export async function uploadToPresigned(
  url: string,
  body: Blob,
  onProgress?: (loaded: number, total: number) => void,
): Promise<void> {
  if (USE_MOCK) return mockBackend.uploadToPresigned(url, body, onProgress)

  // fetch() doesn't expose upload progress in the browser; use XHR.
  return new Promise<void>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', url)
    // Must match the ContentType the server signed the presigned URL with
    // (deploy/handlers/api/upload_url.py uses 'application/octet-stream' for
    // both PUTs). Without an explicit setRequestHeader the browser would
    // auto-add a Content-Type derived from Blob.type (e.g. 'application/json'
    // for a .json File), producing a SignatureDoesNotMatch 403 against the
    // server's canonical signing string.
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    // Intentionally NO Authorization header here: the URL is already presigned
    // with a SigV4 query string, and S3 rejects requests that try to combine
    // SigV4 query auth with a Bearer header (the canonical signing string
    // would not match). The PUT only needs Content-Type.
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(e.loaded, e.total)
    }
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve()
      else reject(new HttpError(xhr.status, { message: xhr.statusText }))
    }
    xhr.onerror = () =>
      reject(new HttpError(0, { message: 'network error during PUT' }))
    xhr.send(body)
  })
}

// Poll for the verdict. 409 means "still running" — surface as a sentinel
// rather than an exception so the caller can keep polling. The 409 body now
// (per subtask 14) carries a RunningResponse with progress + carbon blocks;
// the field is optional so very-early polls before subtask 14's backend
// ships still parse as { state: 'running' } with running=undefined and the
// FE renders the both-null fallback.
export type PollResult =
  | { state: 'running'; running?: RunningResponse }
  | { state: 'done'; result: RequestResult }
  | { state: 'error'; status: number; error: ApiError | undefined }

export async function pollResult(requestId: string): Promise<PollResult> {
  if (USE_MOCK) return mockBackend.pollResult(requestId)
  // Real-backend branch: fetch manually so we can read the 409 body, which
  // fetchJson() throws away inside HttpError.payload as a generic ApiError.
  const headers = authHeader()
  const res = await fetch(`${API_BASE_URL}/requests/${requestId}/result`, {
    headers: Object.keys(headers).length ? headers : undefined,
  })
  if (res.status === 401) {
    handle401(401)
    return {
      state: 'error',
      status: 401,
      error: { error_code: 'UNAUTHORIZED', message: 'Session expired' },
    }
  }
  if (res.status === 200) {
    const result = (await readJson<RequestResult>(res)) as RequestResult
    return { state: 'done', result }
  }
  if (res.status === 409) {
    // Backend may not have written the enrichment yet (e.g., subtask 14
    // not deployed). Default to running=undefined and let the FE render
    // the both-null fallback.
    const body = await readJson<RunningResponse>(res).catch(() => undefined)
    return { state: 'running', running: body }
  }
  const errBody = await readJson<ApiError>(res).catch(() => undefined)
  return { state: 'error', status: res.status, error: errBody }
}
