// Tests the auth integration on the API client.
//
// We need VITE_USE_MOCK=false to exercise the real fetch path; we stub fetch
// for the assertions. The other tests in the suite (App.test.tsx and the
// view tests) stay on USE_MOCK=true, so they keep working as long as we
// scope the env override to this file via `vi.stubEnv`.

import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from 'vitest'

describe('api/client auth integration', () => {
  beforeEach(() => {
    vi.resetModules()
    vi.stubEnv('VITE_USE_MOCK', 'false')
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.test')
  })
  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('attaches Authorization: Bearer <token> when a token getter is registered', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(
        new Response(JSON.stringify({ request_id: 'req-1' }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
      )

    const mod = await import('./client')
    mod.setAuthTokenGetter(() => 'ID_TOKEN_ABC')

    await mod.postRequest({ species: 'chinook', life_stage: 'adult' })

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [, init] = fetchSpy.mock.calls[0]
    const headers = (init?.headers ?? {}) as Record<string, string>
    expect(headers.Authorization).toBe('Bearer ID_TOKEN_ABC')
  })

  it('omits the Authorization header when no getter is registered', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(
        new Response(JSON.stringify({ request_id: 'req-2' }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
      )

    const mod = await import('./client')
    mod.setAuthTokenGetter(null)

    await mod.postRequest({ species: 'chinook', life_stage: 'adult' })

    const [, init] = fetchSpy.mock.calls[0]
    const headers = (init?.headers ?? {}) as Record<string, string>
    expect(headers.Authorization).toBeUndefined()
  })

  it('fires onUnauthorized and throws on a 401 response from fetchJson', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response('{"error_code":"UNAUTHORIZED","message":"nope"}', {
        status: 401,
        headers: { 'content-type': 'application/json' },
      }),
    )

    const mod = await import('./client')
    const onUnauth = vi.fn()
    mod.setAuthTokenGetter(() => 'BAD_TOKEN')
    mod.setOnUnauthorized(onUnauth)

    await expect(
      mod.postRequest({ species: 'chinook', life_stage: 'adult' }),
    ).rejects.toBeInstanceOf(mod.HttpError)
    expect(onUnauth).toHaveBeenCalledTimes(1)
  })

  it('returns a 401 PollResult state and fires onUnauthorized when result endpoint rejects the token', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response('', { status: 401 }),
    )

    const mod = await import('./client')
    const onUnauth = vi.fn()
    mod.setAuthTokenGetter(() => 'STALE_TOKEN')
    mod.setOnUnauthorized(onUnauth)

    const r = await mod.pollResult('req-1')
    expect(r.state).toBe('error')
    if (r.state === 'error') {
      expect(r.status).toBe(401)
    }
    expect(onUnauth).toHaveBeenCalledTimes(1)
  })
})
