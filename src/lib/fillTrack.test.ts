import { describe, expect, it } from 'vitest'
import type { PoseTrack } from '../analysis/types'
import { fillTrack } from './fillTrack'

function track(n: number, hidden: (i: number) => boolean, dx = 0): PoseTrack {
  return {
    fps: 10, width: 100, height: 100,
    frames: Array.from({ length: n }, (_, i) => ({
      t: i / 10,
      lm: Array.from({ length: 33 }, (_, j) => ({
        x: (j === 15 ? 0.3 : 0.5) + i * dx,
        y: j === 15 ? 0.4 : 0.5,
        v: j === 15 && hidden(i) ? 0.1 : 0.9,
      })),
    })),
  } as PoseTrack
}

describe('fillTrack', () => {
  it('fills a short gap relative to the shoulder so the wrist moves with the body', () => {
    const input = track(10, (i) => i >= 3 && i <= 6, 0.01)
    const out = fillTrack(input)
    for (let i = 3; i <= 6; i++) {
      expect(out.frames[i]!.lm![15]!.v).toBe(0.5)
      expect(out.frames[i]!.lm![15]!.x).toBeCloseTo(0.3 + i * 0.01)
    }
    expect(input.frames[4]!.lm![15]!.v).toBe(0.1)
  })

  it('leaves gaps longer than the limit and gaps at the ends', () => {
    const out = fillTrack(track(40, (i) => i >= 5 && i <= 30 || i < 2), 2)
    expect(out.frames[15]!.lm![15]!.v).toBe(0.1)
    expect(out.frames[0]!.lm![15]!.v).toBe(0.1)
  })
})
