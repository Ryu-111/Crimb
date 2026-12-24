import { contactColors, contactLimbs, formatVerticalLoad, type WallBones } from '../lib/arch'
import { forwardRef, useEffect, useImperativeHandle, useRef } from 'react'
import type { Frame, PoseTrack } from '../analysis/types'
import { LM } from '../analysis/geometry'

export const BONES: [number, number][] = [
  [LM.leftShoulder, LM.rightShoulder],
  [LM.leftShoulder, LM.leftElbow],
  [LM.leftElbow, LM.leftWrist],
  [LM.rightShoulder, LM.rightElbow],
  [LM.rightElbow, LM.rightWrist],
  [LM.leftShoulder, LM.leftHip],
  [LM.rightShoulder, LM.rightHip],
  [LM.leftHip, LM.rightHip],
  [LM.leftHip, LM.leftKnee],
  [LM.leftKnee, LM.leftAnkle],
  [LM.rightHip, LM.rightKnee],
  [LM.rightKnee, LM.rightAnkle],
]

/** 手首・足首から指先・つま先（接触点）へ。接触があるときだけ描く */
export const LIMB_TIPS: [number, number][] = [
  [LM.leftWrist, 19],
  [LM.rightWrist, 20],
  [LM.leftAnkle, 31],
  [LM.rightAnkle, 32],
]

export interface VideoOverlayHandle {
  seek: (t: number) => void
  currentTime: () => number
  player: () => HTMLVideoElement | null
}

/** 前後のコマの姿勢を線形補間する。骨格のコマ間隔は動画より粗いので、そのままだと遅れて飛ぶ */
export function frameAt(track: PoseTrack, t: number): Frame | undefined {
  const last = track.frames.length - 1
  const x = Math.min(last, Math.max(0, t * track.fps))
  const i = Math.floor(x)
  const a = track.frames[i]
  const b = track.frames[Math.min(last, i + 1)]
  const k = x - i
  if (!a?.lm || !b?.lm || k === 0) return k < 0.5 || !b ? a : b
  const lm = a.lm.map((p, n) => {
    const q = b.lm![n]!
    return { x: p.x + (q.x - p.x) * k, y: p.y + (q.y - p.y) * k, v: Math.min(p.v, q.v) }
  })
  return { ...a, t, lm }
}

function comOf(f: Frame): { x: number; y: number } | null {
  const lm = f.lm
  if (!lm) return null
  const ids = [LM.leftShoulder, LM.rightShoulder, LM.leftHip, LM.rightHip, LM.leftHip, LM.rightHip]
  return {
    x: ids.reduce((a, i) => a + lm[i]!.x, 0) / ids.length,
    y: ids.reduce((a, i) => a + lm[i]!.y, 0) / ids.length,
  }
}

/** 動画の上に骨格と重心の軌跡を重ねて表示 */
const VideoOverlay = forwardRef<VideoOverlayHandle, { src?: string; sources?: string[]; track: PoseTrack; wallBones?: WallBones; compact?: boolean; trail?: boolean }>(function VideoOverlay(
  { src, sources, track, wallBones, compact, trail = true },
  ref,
) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)

  useImperativeHandle(ref, () => ({
    player: () => videoRef.current,
    currentTime: () => videoRef.current?.currentTime ?? 0,
    seek: (t: number) => {
      const v = videoRef.current
      if (!v) return
      v.currentTime = t
      v.scrollIntoView({ behavior: 'smooth', block: 'center' })
    },
  }))

  useEffect(() => {
    let raf = 0
    const draw = () => {
      const v = videoRef.current
      const c = canvasRef.current
      const ctx = c?.getContext('2d')
      if (c && ctx) {
        const w = c.clientWidth
        const h = c.clientHeight
        if (c.width !== w * devicePixelRatio) {
          c.width = w * devicePixelRatio
          c.height = h * devicePixelRatio
        }
        ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0)
        ctx.clearRect(0, 0, w, h)
        const t = v?.currentTime ?? 0
        // 重心の軌跡（ここまで）。画面座標なので、カメラが動く動画では体から外れる
        if (trail) {
        ctx.strokeStyle = 'rgba(251,191,36,0.8)'
        ctx.lineWidth = 2
        ctx.beginPath()
        let started = false
        for (const f of track.frames) {
          if (f.t > t) break
          const c0 = comOf(f)
          if (!c0) continue
          if (started) ctx.lineTo(c0.x * w, c0.y * h)
          else ctx.moveTo(c0.x * w, c0.y * h)
          started = true
        }
        ctx.stroke()
        }
        const f = frameAt(track, t)
        if (f?.lm) {
          ctx.strokeStyle = '#38bdf8'
          ctx.lineWidth = 3
          for (const [a, b] of BONES) {
            const p = f.lm[a]!
            const q = f.lm[b]!
            if (p.v < 0.5 || q.v < 0.5) continue
            ctx.beginPath()
            ctx.moveTo(p.x * w, p.y * h)
            ctx.lineTo(q.x * w, q.y * h)
            ctx.stroke()
          }
          ctx.fillStyle = '#f97316'
          for (const i of [LM.leftWrist, LM.rightWrist, LM.leftAnkle, LM.rightAnkle]) {
            const p = f.lm[i]!
            if (p.v < 0.5) continue
            ctx.beginPath()
            ctx.arc(p.x * w, p.y * h, 5, 0, Math.PI * 2)
            ctx.fill()
          }
        }
        const contacts = wallBones?.contacts?.[Math.round(t * wallBones.fps)]
        const labels: { x: number; y: number; width: number; text: string }[] = []
        contacts?.forEach((contact, limb) => {
          if (!contact) return
          const color = contactColors[limb < 2 ? 0 : 1]
          const anchor = f?.lm?.[LIMB_TIPS[limb]![0]]
          if (anchor && anchor.v >= 0.5) {
            ctx.strokeStyle = '#38bdf8'
            ctx.lineWidth = 3
            ctx.beginPath()
            ctx.moveTo(anchor.x * w, anchor.y * h)
            ctx.lineTo(contact.video[0]! * w, contact.video[1]! * h)
            ctx.stroke()
          }
          ctx.beginPath()
          const px = contact.video[0]! * w
          const py = contact.video[1]! * h
          ctx.arc(px, py, 10, 0, Math.PI * 2)
          ctx.fillStyle = color + '55'
          ctx.fill()
          ctx.strokeStyle = '#0f172a'
          ctx.lineWidth = 5
          ctx.stroke()
          ctx.strokeStyle = color
          ctx.lineWidth = 3
          ctx.stroke()
          const text = `${contactLimbs[limb]} ${formatVerticalLoad(contact.verticalLoadBodyWeight)}${contact.verticalLoadQuality === 'reference' ? ' 参考' : ''}`
          ctx.font = 'bold 12px system-ui'
          const width = Math.min(ctx.measureText(text).width + 8, w)
          const x = Math.max(0, Math.min(w - width, limb % 2 === 0 ? px - width - 12 : px + 12))
          const options = [py - 9, py + 12, py - 30, py + 33].map((top) => Math.max(0, Math.min(h - 18, top)))
          const y = options.find((top) => labels.every((label) =>
            x + width <= label.x || label.x + label.width <= x || top + 18 <= label.y || label.y + 18 <= top
          ))
          if (y !== undefined) labels.push({ x, y, width, text })
        })
        for (const label of labels) {
          ctx.fillStyle = '#020617'
          ctx.fillRect(label.x, label.y, label.width, 18)
          ctx.fillStyle = '#fff'
          ctx.textAlign = 'left'
          ctx.textBaseline = 'middle'
          ctx.fillText(label.text, label.x + 4, label.y + 9, label.width - 8)
        }
      }
      raf = requestAnimationFrame(draw)
    }
    raf = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(raf)
  }, [track, wallBones, trail])

  return (
    <div
      className="relative mx-auto overflow-hidden rounded-xl bg-black"
      style={{
        aspectRatio: `${track.width} / ${track.height}`,
        width: `min(100%, calc(${compact ? '6rem' : '60vh'} * ${track.width / track.height}))`,
      }}
    >
      {src || sources ? (
        <video ref={videoRef} src={src} controls={!compact} playsInline muted preload={sources ? 'metadata' : undefined} className="absolute inset-0 h-full w-full">
          {sources?.map((url) => <source key={url} src={url} />)}
        </video>
      ) : (
        <div className="absolute inset-x-0 top-3 text-center text-xs text-slate-400">動画は保存されていません（骨格のみ表示）</div>
      )}
      <canvas ref={canvasRef} aria-hidden="true" data-testid="pose-overlay" className="pointer-events-none absolute inset-0 h-full w-full" />
    </div>
  )
})

export default VideoOverlay
