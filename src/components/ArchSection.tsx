import { Component, lazy, Suspense, useEffect, useState, type ReactNode } from 'react'
import { archAvailable, isValidHeight, loadHeight, type ArchResult, type WallBones } from '../lib/arch'
import type { ArchJob } from '../lib/draft'
import { Link } from 'react-router-dom'
import AdviceList from './AdviceList'
import HeightField from './HeightField'

const ArchWall = lazy(() => import('./ArchWall'))
const STATE: Record<ArchJob['state'], string> = { sending: '動画を送信中', queued: '順番待ち', running: '解析中', done: '結果を受信中', failed: '失敗' }

/** WebGL が使えないなどで壁の表示だけが失敗しても、助言と端末内の結果は残す */
class WallBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  render() {
    return this.state.failed ? (
      <p role="alert" className="text-sm text-amber-300">
        この端末では壁の 3D を表示できませんでした。助言は下に表示しています。
      </p>
    ) : (
      this.props.children
    )
  }
}

/** 同一オリジンの Mac に解析 API があるか（undefined = 確認中） */
export function useArchAvailable(): boolean | undefined {
  const [available, setAvailable] = useState<boolean>()
  useEffect(() => {
    const c = new AbortController()
    archAvailable(c.signal).then((ok) => !c.signal.aborted && setAvailable(ok))
    return () => c.abort()
  }, [])
  return available
}

export function ArchResultView({ result, heightCm, onSeek, wallBones, currentTime, jobId }: Pick<Props, 'heightCm' | 'onSeek'> & { result: ArchResult; wallBones?: WallBones; currentTime?: () => number; jobId?: string }) {
  return (
    <>
      <WallBoundary>
        <Suspense fallback={<p className="text-sm text-slate-400">3D を準備中…</p>}>
          <ArchWall wall={result.wall} bones={wallBones} currentTime={currentTime} onSeek={onSeek} textureBase={jobId && `/jobs/${jobId}`} />
        </Suspense>
      </WallBoundary>
      {heightCm && <p className="text-xs text-slate-400">入力した身長 {heightCm} cm</p>}
      {result.advice.length === 0 ? (
        <p className="text-sm text-slate-400">Mac からの助言はまだありません。</p>
      ) : (
        <AdviceList
          advice={result.advice.map((a, i) => ({ id: `arch-${i}`, severity: 'low', title: a.title, detail: a.observation, t: a.startSec }))}
          onJump={onSeek}
        />
      )}
    </>
  )
}

interface Props {
  result?: ArchResult
  resultJobId?: string
  heightCm?: number
  /** この記録の Mac 解析の進み具合 */
  job?: ArchJob
  /** 送れる動画があるときだけ渡す */
  onSend?: (heightCm: number) => void
  onCancel: () => void
  onSeek?: (t: number) => void
}

export default function ArchSection({ result, resultJobId, heightCm, job, onSend, onCancel, onSeek }: Props) {
  const available = useArchAvailable()
  const [height, setHeight] = useState(() => (heightCm ? String(heightCm) : loadHeight()))
  const running = job && job.state !== 'done' && job.state !== 'failed'
  const cm = Number(height)

  return (
    <div className="space-y-3" data-testid="arch-section">
      {result && resultJobId && (
        <Link className="inline-flex min-h-11 items-center text-accent underline" to={`/mac-result/${resultJobId}`}>
          動画・3D・助言の結果を開く
        </Link>
      )}
      {result && <ArchResultView result={result} heightCm={heightCm} onSeek={onSeek} jobId={resultJobId} />}
      {running && (
        <div className="flex items-center justify-between gap-2 rounded-xl bg-slate-800/50 p-3">
          <p aria-live="polite" className="text-sm">
            Mac で解析中（{STATE[job.state]}
            {job.stage ? `・${job.stage}` : ''}）… 数分かかることがあります
          </p>
          <button className="min-h-11 shrink-0 rounded-lg bg-slate-700 px-4" onClick={onCancel}>
            中止
          </button>
        </div>
      )}
      {job?.state === 'failed' && (
        <p role="alert" className="text-sm text-rose-400">
          {job.error}。端末内の解析結果はそのまま使えます。
        </p>
      )}
      {!result && !job && available === false && (
        <p className="text-sm text-slate-400">Mac の解析サーバーにつながっていないため、端末内の解析結果だけを表示しています。</p>
      )}
      {available && !onSend && !result && !job && <p className="text-sm text-slate-400">動画を端末に保存していない記録は、Mac で解析できません。</p>}
      {available && onSend && !running && (
        <div className="space-y-3 rounded-xl bg-slate-800/50 p-4">
          <SendNote />
          <HeightField value={height} onChange={setHeight} />
          <button
            className="min-h-11 w-full rounded-xl bg-accent py-2 font-bold text-slate-950 disabled:opacity-50"
            disabled={!isValidHeight(cm)}
            onClick={() => onSend(cm)}
          >
            {result || job ? '動画を Mac に送って解析し直す' : '動画を Mac に送って解析'}
          </button>
        </div>
      )}
    </div>
  )
}

export function SendNote() {
  return (
    <p className="text-sm text-slate-300">
      動画を <strong>Mac（このページの配信元 {location.host}）</strong> に送り、壁の 3D と時刻付きの助言を作ります。ほかのサーバーやクラウドには送りません。
    </p>
  )
}
