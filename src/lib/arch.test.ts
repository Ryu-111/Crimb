import { afterEach, describe, expect, it, vi } from 'vitest'
import { analyzeArch, archAvailable, isArchResult, isValidHeight } from './arch'

const ok = {
  wall: { vertices: [[0, 0, 0], [1, 0, 0], [0, 1, 0.2]], triangles: [[0, 1, 2]] },
  advice: [{ title: '足を使う', observation: '右足が浮いています', startSec: 3.5 }],
}

describe('isArchResult', () => {
  it('accepts the contract shape', () => expect(isArchResult(ok)).toBe(true))
  it('rejects out-of-range triangle indices', () =>
    expect(isArchResult({ ...ok, wall: { ...ok.wall, triangles: [[0, 1, 3]] } })).toBe(false))
  it('rejects non-finite vertices and 2D vertices', () => {
    expect(isArchResult({ ...ok, wall: { ...ok.wall, vertices: [[0, 0, NaN], [1, 0, 0], [0, 1, 0]] } })).toBe(false)
    expect(isArchResult({ ...ok, wall: { ...ok.wall, vertices: [[0, 0], [1, 0], [0, 1]] } })).toBe(false)
  })
  it('rejects advice without a valid time', () => {
    expect(isArchResult({ ...ok, advice: [{ title: 'a', observation: 'b', startSec: -1 }] })).toBe(false)
    expect(isArchResult({ ...ok, advice: [{ title: 'a', observation: 'b' }] })).toBe(false)
  })
  it('accepts a texture only with one uv per vertex in 0..1 and a plain file name', () => {
    const uv = [[0, 0], [1, 0], [0, 1]]
    expect(isArchResult({ ...ok, wall: { ...ok.wall, uv, texture: 'texture.jpg' } })).toBe(true)
    expect(isArchResult({ ...ok, wall: { ...ok.wall, uv } })).toBe(false)
    expect(isArchResult({ ...ok, wall: { ...ok.wall, uv: uv.slice(1), texture: 'texture.jpg' } })).toBe(false)
    expect(isArchResult({ ...ok, wall: { ...ok.wall, uv: [[0, 0], [1, 0], [0, 2]], texture: 'texture.jpg' } })).toBe(false)
    expect(isArchResult({ ...ok, wall: { ...ok.wall, uv, texture: '../input.mp4' } })).toBe(false)
    expect(isArchResult({ ...ok, wall: { ...ok.wall, uv, texture: 'https://x/a.jpg' } })).toBe(false)
  })
  it('rejects non-objects', () => {
    expect(isArchResult(null)).toBe(false)
    expect(isArchResult('<!doctype html>')).toBe(false)
  })
})

describe('api', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('treats an SPA html fallback as unavailable', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<!doctype html>', { status: 200 })))
    expect(await archAvailable()).toBe(false)
  })
  it('is available when GET /api/jobs returns an array', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Response.json([])))
    expect(await archAvailable()).toBe(true)
  })
  it('posts the video blob as-is, polls the job and reads the result', async () => {
    const replies = [
      Response.json({ id: '1765-abc' }),
      Response.json({ state: 'queued', stage: '' }),
      Response.json({ state: 'running', stage: 'wall' }),
      Response.json({ state: 'done', stage: 'view' }),
      Response.json({ ...ok, extra: 1 }),
    ]
    const fetch = vi.fn(async (_url: string, _init?: RequestInit) => replies.shift()!)
    vi.stubGlobal('fetch', fetch)
    const blob = new Blob(['v'], { type: 'video/webm' })
    const stages: string[] = []
    const r = await analyzeArch(blob, 168, { pollMs: 0, onStage: (s, st) => stages.push(`${s}:${st}`) })
    expect(r).toEqual({ id: '1765-abc', result: ok })
    const [url, init] = fetch.mock.calls[0]!
    expect(url).toBe('/api/jobs')
    expect(init?.method).toBe('POST')
    expect(init?.body).toBe(blob)
    expect(init?.headers).toMatchObject({ 'Content-Type': 'video/webm', 'X-Crimb': '1', 'X-Crimb-Height-Cm': '168' })
    expect(fetch.mock.calls.map((c) => c[0])).toEqual(['/api/jobs', '/api/jobs/1765-abc', '/api/jobs/1765-abc', '/api/jobs/1765-abc', '/api/jobs/1765-abc/result'])
    expect(stages).toEqual(['queued:', 'running:wall', 'done:view'])
  })
  it('reports a failed job with its stage', async () => {
    const replies = [Response.json({ id: 'a1' }), Response.json({ state: 'failed', stage: 'depth' })]
    vi.stubGlobal('fetch', vi.fn(async () => replies.shift()!))
    await expect(analyzeArch(new Blob(), 168, { pollMs: 0 })).rejects.toThrow('depth')
  })
  it('rejects an unsafe job id', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ id: '../x' })))
    await expect(analyzeArch(new Blob(), 168, { pollMs: 0 })).rejects.toThrow('受付番号')
  })
  it('rejects a bad height before sending', async () => {
    const fetch = vi.fn()
    vi.stubGlobal('fetch', fetch)
    await expect(analyzeArch(new Blob(), 20)).rejects.toThrow('身長')
    expect(fetch).not.toHaveBeenCalled()
    expect(isValidHeight(168)).toBe(true)
  })
})
