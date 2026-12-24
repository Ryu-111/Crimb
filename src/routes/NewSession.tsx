import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useDraft } from '../lib/draft'
import type { SessionMeta } from '../db/db'
import MetaFields from '../components/MetaFields'
import HeightField from '../components/HeightField'
import { SendNote, useArchAvailable } from '../components/ArchSection'
import { archAvailable as checkArchAvailable, isValidHeight, loadHeight, saveHeight, submitArch } from '../lib/arch'

export default function NewSession() {
  const navigate = useNavigate()
  const { setDraft, startArch } = useDraft()
  const archAvailable = useArchAvailable()
  const [rechecked, setRechecked] = useState(false)
  const [useMac, setUseMac] = useState(false)
  const [height, setHeight] = useState(loadHeight)
  const [file, setFile] = useState<File | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  // 初回だけ撮影のコツを開いておく（localStorage が使えない環境では毎回開く）
  const [firstVisit] = useState(() => {
    try {
      const seen = localStorage.getItem('crimb:tips-seen')
      localStorage.setItem('crimb:tips-seen', '1')
      return !seen
    } catch {
      return true
    }
  })
  const [meta, setMeta] = useState<SessionMeta>({ problemName: '', grade: '5級', wallAngle: '垂壁', sent: true, notes: '' })

  const macAvailable = archAvailable === true || rechecked
  const macOn = macAvailable && useMac
  const cm = Number(height)

  const recheck = async () => {
    const ok = await checkArchAvailable()
    if (ok) setRechecked(true)
  }

  const start = () => {
    if (!file || (macOn && !isValidHeight(cm))) return
    const url = URL.createObjectURL(file)
    setDraft({ file, url, meta })
    // Mac の解析は端末内の解析と並行して進める（結果画面で受け取る）
    if (macOn) {
      saveHeight(cm)
      startArch(url, file, cm)
    }
    navigate('/analyze')
  }

  const sendToMac = async () => {
    if (!macAvailable || !file || !isValidHeight(cm) || submitting) return
    setSubmitting(true)
    setSubmitError(null)
    try {
      await submitArch(file, cm)
      saveHeight(cm)
      navigate('/')
    } catch (e: unknown) {
      setSubmitError(e instanceof Error ? e.message : 'Mac への送信に失敗しました')
      setSubmitting(false)
    }
  }

  return (
    <section className="space-y-4">
      <h1 className="text-xl font-bold">動画を解析</h1>

      <div className="grid grid-cols-2 gap-2">
        <label className="cursor-pointer rounded-xl bg-slate-800 p-4 text-center focus-within:ring-2 focus-within:ring-accent">
          <div className="text-2xl">📹</div>
          <div className="text-sm">撮影する</div>
          <input
            type="file"
            accept="video/*"
            capture="environment"
            className="sr-only"
            disabled={submitting}
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null)
              setSubmitError(null)
            }}
          />
        </label>
        <label className="cursor-pointer rounded-xl bg-slate-800 p-4 text-center focus-within:ring-2 focus-within:ring-accent">
          <div className="text-2xl">🗂️</div>
          <div className="text-sm">動画を選ぶ</div>
          <input
            type="file"
            accept="video/*"
            className="sr-only"
            data-testid="video-input"
            disabled={submitting}
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null)
              setSubmitError(null)
            }}
          />
        </label>
      </div>
      {file && <p className="truncate text-sm text-lime-400">✓ {file.name}</p>}

      <div className="space-y-3 rounded-xl bg-slate-800/50 p-4">
        <p className="text-sm font-semibold">Mac（このページの配信元）で解析</p>
        {macAvailable ? (
          <>
            <SendNote />
            <p className="text-xs text-slate-400">
              履歴に移るまで、この画面を開いたままにしてください。受付後は画面を閉じても Mac で解析が続き、履歴から結果を開けます。
            </p>
            <HeightField value={height} onChange={setHeight} />
            <button
              className="min-h-11 w-full rounded-xl bg-accent py-3 font-bold text-slate-950 disabled:opacity-40"
              disabled={!file || !isValidHeight(cm) || submitting}
              onClick={() => void sendToMac()}
            >
              {submitting ? 'Mac に送信中…' : 'Mac に送って解析'}
            </button>
            {submitError && (
              <p role="alert" className="text-sm text-rose-400">
                {submitError}
              </p>
            )}
          </>
        ) : archAvailable === undefined && !rechecked ? (
          <p aria-live="polite" className="text-sm text-slate-400">Mac の解析サーバーを確認中…</p>
        ) : (
          <>
            <p role="alert" className="text-sm text-amber-300">Mac の解析サーバーに接続できません。接続後にもう一度お試しください。</p>
            <button className="min-h-11 rounded-lg bg-slate-700 px-4" onClick={() => void recheck()}>再確認</button>
          </>
        )}
      </div>

      <details className="rounded-lg bg-slate-800/50 p-3 text-sm text-slate-300" open={firstVisit}>
        <summary className="cursor-pointer">上手に撮るコツ</summary>
        <ul className="mt-2 list-disc space-y-1 pl-5">
          <li>スマホは三脚や床に置いて固定する</li>
          <li>壁の正面から、手足の先まで全身が常に入るように</li>
          <li>縦向きで、課題全体（スタートからゴール）を収める</li>
          <li>明るい場所で、他の人が映り込まないように</li>
        </ul>
      </details>

      <p className="text-xs text-slate-400">以下は端末内で解析するときの設定です。Mac への直接送信には使いません。</p>
      <MetaFields meta={meta} onChange={setMeta} />
      {macAvailable && (
        <label className="flex min-h-11 items-center gap-2 text-sm font-semibold">
          <input type="checkbox" checked={useMac} onChange={(e) => setUseMac(e.target.checked)} />
          Mac にも送って壁の 3D と助言を作る
        </label>
      )}
      <button
        className="w-full rounded-xl bg-slate-700 py-4 text-lg font-bold text-slate-100 disabled:opacity-40"
        disabled={!file || (macOn && !isValidHeight(cm)) || submitting}
        onClick={start}
      >
        解析スタート
      </button>
      <p className="text-center text-xs text-slate-400">
        {macOn ? '「解析スタート」はこの端末内で解析し、Mac（このページの配信元）にも送ります。それ以外には送信しません' : '動画は端末の中だけで解析され、外部には送信されません'}
      </p>
    </section>
  )
}
