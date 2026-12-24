import type { PoseTrack } from '../analysis/types'

/** 腕・脚の関節 → 付け根（肩・股関節）。付け根からの相対位置で補間すると体と一緒に動く */
const PARENT: Record<number, number> = {
  13: 11, 15: 11, 17: 11, 19: 11, 21: 11,
  14: 12, 16: 12, 18: 12, 20: 12, 22: 12,
  25: 23, 27: 23, 29: 23, 31: 23,
  26: 24, 28: 24, 30: 24, 32: 24,
}
const SEEN = 0.5

/**
 * 体に隠れて一時的に見えない手足の関節を、前後の見えているコマから補間する。
 * 付け根が見えていて、欠けが maxGapSec 以内のときだけ。補間した点の v は SEEN（表示の下限）にする。
 * 入力は変更しない。
 */
export function fillTrack(track: PoseTrack, maxGapSec = 2): PoseTrack {
  const maxGap = Math.round(maxGapSec * track.fps)
  const frames = track.frames.map((f) => (f.lm ? { ...f, lm: f.lm.map((p) => ({ ...p })) } : f))
  for (const [jointKey, root] of Object.entries(PARENT)) {
    const joint = Number(jointKey)
    const seen = (i: number) => {
      const lm = frames[i]!.lm
      return !!lm && lm[joint]!.v >= SEEN && lm[root]!.v >= SEEN
    }
    let last = -1
    for (let i = 0; i < frames.length; i++) {
      if (!seen(i)) continue
      if (last >= 0 && i - last > 1 && i - last <= maxGap + 1) {
        const a = frames[last]!.lm!
        const b = frames[i]!.lm!
        const ra = { x: a[joint]!.x - a[root]!.x, y: a[joint]!.y - a[root]!.y }
        const rb = { x: b[joint]!.x - b[root]!.x, y: b[joint]!.y - b[root]!.y }
        for (let t = last + 1; t < i; t++) {
          const lm = frames[t]!.lm
          if (!lm || lm[root]!.v < SEEN) continue
          const w = (t - last) / (i - last)
          lm[joint] = {
            x: lm[root]!.x + ra.x + (rb.x - ra.x) * w,
            y: lm[root]!.y + ra.y + (rb.y - ra.y) * w,
            v: SEEN,
          }
        }
      }
      last = i
    }
  }
  return { ...track, frames }
}
