import { useCallback, useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { ArchResultView } from '../components/ArchSection'
import { isArchResult, isWallBones, type ArchResult, type WallBones } from '../lib/arch'
import VideoOverlay, { type VideoOverlayHandle } from '../components/VideoOverlay'
import { isTrack } from '../db/backup'
import { fillTrack } from '../lib/fillTrack'
import type { PoseTrack } from '../analysis/types'

export default function MacResult() {
  const { id } = useParams()
  if (!id || !/^[a-z0-9-]{1,40}$/.test(id)) {
    return <p role="alert">この結果リンクは無効です。</p>
  }
  return <StoredResult key={id} id={id} />
}

function StoredResult({ id }: { id: string }) {
  const video = useRef<HTMLVideoElement>(null)
  const overlay = useRef<VideoOverlayHandle>(null)
  const [result, setResult] = useState<ArchResult>()
  const [track, setTrack] = useState<PoseTrack>()
  const [wallBones, setWallBones] = useState<WallBones>()
  const player = useCallback(() => overlay.current?.player() ?? video.current, [])
  const currentTime = useCallback(() => player()?.currentTime ?? 0, [player])
  const seek = useCallback((time: number) => {
    const media = player()
    if (media) media.currentTime = time
  }, [player])
  const [expandedOnPhone, setExpanded] = useState(false)
  const desktop = useDesktop()
  const expanded = desktop || expandedOnPhone
  const [playing, setPlaying] = useState(false)
  const [playFailed, setPlayFailed] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const [failed, setFailed] = useState(false)
  const sources = [`/jobs/${id}/preview.mp4`, ...['mp4', 'mov', 'webm'].map((extension) => `/jobs/${id}/input.${extension}`)]

  useEffect(() => {
    const request = new AbortController()
    async function load() {
      try {
        const response = await fetch(`/api/jobs/${id}/result`, { signal: request.signal, cache: 'no-store' })
        if (!response.ok) throw new Error()
        const data: unknown = await response.json()
        if (!isArchResult(data)) throw new Error()
        const [bones, projected] = await Promise.all(
          ['bones.json', 'wall-bones.json'].map((file) =>
            fetch(`/jobs/${id}/${file}`, { signal: request.signal })
              .then((response): Promise<unknown> | null => response.ok ? response.json() : null)
              .catch(() => null),
          ),
        )
        if (!request.signal.aborted) {
          if (isWallBones(projected)) setWallBones(projected)
          if (isTrack(bones)) setTrack(fillTrack(bones))
          setResult(data)
        }
      } catch {
        if (!request.signal.aborted) setFailed(true)
      }
    }
    void load()
    return () => request.abort()
  }, [id])

  return (
    <section className="space-y-4">
      <h1 className="text-xl font-bold">壁の3Dとアドバイス</h1>
      {failed && <p role="alert">Mac に保存した解析結果を開けませんでした。</p>}
      {!result && !failed && <p role="status">解析結果を読み込み中…</p>}
      {result && (
        <div className="space-y-4 lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-start lg:gap-6 lg:space-y-0">
          <div className={`${expanded ? '' : 'sticky top-0 z-10 flex items-center gap-3'} rounded-xl border border-slate-700 bg-slate-900 p-2 lg:sticky lg:top-0`}>
            <div className={expanded ? '' : 'w-28 shrink-0'}
              onPlayCapture={() => {
                setPlaying(true)
                setPlayFailed(false)
              }}
              onPauseCapture={() => setPlaying(false)}
              onEndedCapture={() => setPlaying(false)}
              onTimeUpdateCapture={() => setSeconds(Math.floor(currentTime()))}
            >
              {track ? <VideoOverlay ref={overlay} sources={sources} track={track} wallBones={wallBones} compact={!expanded} trail={false} /> : (
                <video ref={video} aria-label="登攀動画" controls={expanded} playsInline preload="metadata"
                  className={`mx-auto ${expanded ? 'max-h-[45vh]' : 'max-h-24'} w-full rounded-xl bg-black`}>
                  <source src={`/jobs/${id}/preview.mp4`} type="video/mp4" />
                  <source src={`/jobs/${id}/input.mp4`} type="video/mp4" />
                  <source src={`/jobs/${id}/input.mov`} type="video/quicktime" />
                  <source src={`/jobs/${id}/input.webm`} type="video/webm" />
                </video>
              )}
            </div>
            <div className="flex min-h-12 flex-wrap items-center gap-x-2 gap-y-1 px-1">
              <button type="button" className="min-h-11 min-w-24 rounded-lg bg-slate-800 px-3 font-semibold"
                onClick={() => {
                  const media = player()
                  if (!media) return
                  if (media.paused) void media.play().catch(() => setPlayFailed(true))
                  else media.pause()
                }}>{playing ? '一時停止' : '再生'}</button>
              <span className="text-sm tabular-nums text-slate-300">動画 {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</span>
              {!desktop && (
                <button type="button" aria-expanded={expanded} className="min-h-11 rounded-lg px-2 text-sm text-sky-300"
                  onClick={() => setExpanded((value) => !value)}>
                  {expanded ? '動画を縮小' : '動画を拡大'}
                </button>
              )}
              {playFailed && <span role="status" className="text-sm text-amber-300">動画を再生できません</span>}
            </div>
          </div>
          <div className="space-y-4">
            <ArchResultView result={result} wallBones={wallBones} currentTime={currentTime} onSeek={seek} jobId={id} />
          </div>
        </div>
      )}
    </section>
  )
}

/** PC 幅（Tailwind の lg）なら true */
function useDesktop() {
  const query = '(min-width: 1024px)'
  const [match, setMatch] = useState(() => window.matchMedia(query).matches)
  useEffect(() => {
    const media = window.matchMedia(query)
    const update = () => setMatch(media.matches)
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])
  return match
}
