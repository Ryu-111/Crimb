import { describe, expect, it } from 'vitest'
import { configureOrt, wasmThreads } from './threads'

describe('wasmThreads', () => {
  it('cross-origin isolation がなければ 1', () => expect(wasmThreads(false, 8)).toBe(1))
  it('あれば CPU の数、上限 4', () => {
    expect(wasmThreads(true, 2)).toBe(2)
    expect(wasmThreads(true, 8)).toBe(4)
    expect(wasmThreads(true, 0)).toBe(1)
  })
})

describe('configureOrt', () => {
  it('wasm の置き場所を base の ort/ にする', () => {
    const env = { wasm: {} as { numThreads?: number; wasmPaths?: unknown } }
    configureOrt(env, 'https://example.test/app/')
    expect(env.wasm.wasmPaths).toBe('https://example.test/app/ort/')
    expect(env.wasm.numThreads).toBeGreaterThanOrEqual(1)
  })
})
