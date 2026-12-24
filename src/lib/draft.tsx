import { createContext, useContext, useRef, useState, type ReactNode } from 'react'
import type { Analysis, PoseTrack } from '../analysis/types'
import { db, type SessionMeta } from '../db/db'
import { analyzeArch, type ArchResult, type JobState } from './arch'

/** 撮影〜解析〜保存までの未保存データ */
export interface Draft {
  file: File
  url: string
  meta: SessionMeta
  track?: PoseTrack
  analysis?: Analysis
  thumbnail?: Blob
  /** 解析が終わった時刻 */
  createdAt?: number
}

/** Mac の Arch 解析の進み具合。端末内の解析と並行して進み、画面を移っても続く */
export interface ArchJob {
  /** 下書きなら draft.url、保存済みの記録なら `session:<id>` */
  key: string
  heightCm: number
  state: JobState | 'sending'
  stage: string
  result?: ArchResult
  jobId?: string
  error?: string
  /** 保存済みなら、終わったときにこの記録へ書き込む */
  sessionId?: number
}

interface DraftState {
  draft: Draft | null
  setDraft: (d: Draft | null) => void
  arch: ArchJob | null
  startArch: (key: string, video: Blob, heightCm: number, sessionId?: number) => void
  /** 下書きを保存したら、走っている Mac の解析の結果をその記録に書き込むようにする */
  attachArch: (key: string, sessionId: number) => void
  cancelArch: () => void
}

const Ctx = createContext<DraftState | null>(null)

const persist = (j: ArchJob) =>
  j.sessionId !== undefined && j.result
    ? db.sessions.update(j.sessionId, { arch: j.result, archJobId: j.jobId, heightCm: j.heightCm }).catch((e: Error) => alert(`Mac の解析結果を保存できませんでした: ${e.message}`))
    : undefined

export function DraftProvider({ children }: { children: ReactNode }) {
  const [draft, setDraftState] = useState<Draft | null>(null)
  const [arch, setArchState] = useState<ArchJob | null>(null)
  const job = useRef<ArchJob | null>(null)
  const ctrl = useRef<AbortController | null>(null)
  const setArch = (j: ArchJob | null) => {
    job.current = j
    setArchState(j)
  }
  const cancelArch = () => {
    ctrl.current?.abort()
    ctrl.current = null
    setArch(null)
  }

  const setDraft = (d: Draft | null) => {
    setDraftState((prev) => {
      if (prev && prev.url !== d?.url) URL.revokeObjectURL(prev.url)
      return d
    })
    // 別の動画に移ったら、保存されていない下書きの Mac 解析は捨てる
    const j = job.current
    if (j && j.sessionId === undefined && j.key !== d?.url) cancelArch()
  }

  const startArch = (key: string, video: Blob, heightCm: number, sessionId?: number) => {
    ctrl.current?.abort()
    const c = new AbortController()
    ctrl.current = c
    setArch({ key, heightCm, state: 'sending', stage: '', sessionId })
    const update = (patch: Partial<ArchJob>) => {
      if (ctrl.current !== c || !job.current) return
      setArch({ ...job.current, ...patch })
    }
    analyzeArch(video, heightCm, { signal: c.signal, onStage: (state, stage) => update({ state, stage }) }).then(
      ({ id, result }) => {
        update({ state: 'done', result, jobId: id })
        if (ctrl.current === c && job.current) void persist(job.current)
      },
      (e: Error) => update({ state: 'failed', error: e.message }),
    )
  }

  const attachArch = (key: string, sessionId: number) => {
    if (job.current?.key !== key) return
    const attached = { ...job.current, sessionId }
    setArch(attached)
    // The response can arrive while saveSession is writing the new record.
    void persist(attached)
  }

  return <Ctx.Provider value={{ draft, setDraft, arch, startArch, attachArch, cancelArch }}>{children}</Ctx.Provider>
}

export function useDraft(): DraftState {
  const v = useContext(Ctx)
  if (!v) throw new Error('DraftProvider がありません')
  return v
}
