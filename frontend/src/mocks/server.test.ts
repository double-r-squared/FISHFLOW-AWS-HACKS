import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  mockBackend,
  resetMock,
  setMockFixture,
  setMockRunSeconds,
} from './server'

describe('mockBackend', () => {
  beforeEach(() => {
    resetMock()
    setMockRunSeconds(0.05) // 50ms → flips to "done" almost immediately
  })
  afterEach(() => resetMock())

  it('postRequest returns a UploadResponse with both presigned URLs', async () => {
    const r = await mockBackend.postRequest({
      species: 'chinook',
      life_stage: 'adult',
    })
    expect(r.request_id).toMatch(/^[0-9a-f-]{36}$/i)
    expect(r.stl_upload_url).toMatch(/sketch\.stl$/)
    expect(r.input_json_upload_url).toMatch(/input\.json$/)
    expect(r.result_url).toBe(`/requests/${r.request_id}/result`)
  })

  it('pollResult returns "running" before the mock run duration elapses', async () => {
    setMockRunSeconds(5) // longer than the test will wait
    const r = await mockBackend.postRequest({
      species: 'chinook',
      life_stage: 'adult',
    })
    const p = await mockBackend.pollResult(r.request_id)
    expect(p.state).toBe('running')
  })

  it('pollResult returns the not_fish_friendly fixture after run duration elapses', async () => {
    setMockFixture('not_fish_friendly')
    const r = await mockBackend.postRequest({
      species: 'chinook',
      life_stage: 'adult',
    })
    await new Promise((res) => setTimeout(res, 100))
    const p = await mockBackend.pollResult(r.request_id)
    expect(p.state).toBe('done')
    if (p.state !== 'done') return
    expect(p.result.verdict).toBe('NOT_FISH_FRIENDLY')
    expect(p.result.drivers?.length).toBe(8)
    expect(p.result.scaffold_state).toBe(false)
  })

  it('pollResult on the failed fixture returns an error after run duration elapses', async () => {
    setMockFixture('failed')
    const r = await mockBackend.postRequest({
      species: 'chinook',
      life_stage: 'adult',
    })
    await new Promise((res) => setTimeout(res, 100))
    const p = await mockBackend.pollResult(r.request_id)
    expect(p.state).toBe('error')
    if (p.state !== 'error') return
    expect(p.status).toBe(500)
    expect(p.error?.error_code).toBe('OPENFOAM_DIVERGENCE')
  })

  it('pollResult on an unknown request_id returns 404', async () => {
    const p = await mockBackend.pollResult('does-not-exist')
    expect(p.state).toBe('error')
    if (p.state !== 'error') return
    expect(p.status).toBe(404)
  })
})
