/** Mac（このページの配信元）の Arch 解析 API。同一オリジンだけに送る */

export interface ArchWall {
  vertices: number[][]
  triangles: number[][]
  /** 頂点ごとのテクスチャ座標（0..1、v は下向き）。texture と組で付く */
  uv?: number[][]
  /** 同じジョブの中の画像のファイル名。ホールドは元の色、壁は灰色 */
  texture?: string
}

export interface ArchAdvice {
  title: string
  observation: string
  startSec: number
}

export const contactColors = ['#34f5ba', '#ff64bd'] as const

export const contactLimbs = ['左手', '右手', '左足', '右足'] as const

export function formatVerticalLoad(load: number | null | undefined): string {
  if (load == null) return '—'
  const percent = Math.round(load * 100)
  return percent === 0 ? '0%' : `${percent > 0 ? '+' : '−'}${Math.abs(percent)}%`
}

export interface WallBones {
  contacts?: ({ video: number[]; wall: number[] | null; verticalLoadBodyWeight?: number | null; verticalLoadQuality?: 'reference' } | null)[][]
  fps: number
  frames: (number[] | null)[][]
  hipDistanceM?: (number | null)[]
}

export function isWallBones(data: unknown): data is WallBones {
  if (!data || typeof data !== 'object') return false
  const { fps, frames, hipDistanceM, contacts } = data as Record<string, unknown>
  return typeof fps === 'number' && Number.isFinite(fps) && fps > 0 &&
    Array.isArray(frames) && frames.length <= 100_000 && frames.every(
      (frame) => Array.isArray(frame) && frame.length === 33 && frame.every(
        (point) => point === null || (Array.isArray(point) && point.length === 3 && point.every(isNum)),
      ),
    ) && (contacts === undefined || (Array.isArray(contacts) && contacts.length === frames.length &&
      contacts.every((row) => Array.isArray(row) && row.length === 4 && row.every((point) =>
        point === null || (point && Array.isArray(point.video) && point.video.length === 2 &&
          point.video.every(isNum) && (point.verticalLoadBodyWeight == null || isNum(point.verticalLoadBodyWeight)) && (point.verticalLoadQuality === undefined || point.verticalLoadQuality === 'reference') && (point.wall === null ||
            (Array.isArray(point.wall) && point.wall.length === 3 && point.wall.every(isNum)))),
      )))) && (hipDistanceM === undefined || (Array.isArray(hipDistanceM) &&
      hipDistanceM.length === frames.length && hipDistanceM.every((value) => value === null || (isNum(value) && value >= 0))))
}

export interface ArchResult {
  wall: ArchWall
  advice: ArchAdvice[]
}

export const HEIGHT_MIN = 100
export const HEIGHT_MAX = 250
const MAX_VERTICES = 500_000
const MAX_TRIANGLES = 1_000_000
const MAX_ADVICE = 200
const MAX_TEXT = 2_000

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
const isText = (v: unknown): v is string => typeof v === 'string' && v.length <= MAX_TEXT

/** サーバーから来た JSON を形と上限で検証する（DB に保存するため） */
export function isArchResult(x: unknown): x is ArchResult {
  if (!x || typeof x !== 'object') return false
  const { wall, advice } = x as Record<string, unknown>
  if (!wall || typeof wall !== 'object' || !Array.isArray(advice) || advice.length > MAX_ADVICE) return false
  const { vertices, triangles } = wall as Record<string, unknown>
  if (!Array.isArray(vertices) || !Array.isArray(triangles)) return false
  if (vertices.length > MAX_VERTICES || triangles.length > MAX_TRIANGLES) return false
  if (!vertices.every((v) => Array.isArray(v) && v.length === 3 && v.every(isNum))) return false
  const n = vertices.length
  if (!triangles.every((t) => Array.isArray(t) && t.length === 3 && t.every((i) => Number.isInteger(i) && i >= 0 && i < n))) return false
  const { uv, texture } = wall as Record<string, unknown>
  if ((uv === undefined) !== (texture === undefined)) return false
  if (uv !== undefined) {
    if (!Array.isArray(uv) || uv.length !== n || !uv.every((t) => Array.isArray(t) && t.length === 2 && t.every((x) => isNum(x) && x >= 0 && x <= 1))) return false
    if (typeof texture !== 'string' || !/^[a-z0-9-]{1,40}\.jpg$/.test(texture)) return false
  }
  return advice.every((a) => {
    if (!a || typeof a !== 'object') return false
    const { title, observation, startSec } = a as Record<string, unknown>
    return isText(title) && isText(observation) && isNum(startSec) && startSec >= 0
  })
}

/** 余計なキーを落として保存用に組み立て直す */
export function toArchResult(r: ArchResult): ArchResult {
  return {
    wall: { vertices: r.wall.vertices, triangles: r.wall.triangles, ...(r.wall.uv && r.wall.texture ? { uv: r.wall.uv, texture: r.wall.texture } : {}) },
    advice: r.advice.map(({ title, observation, startSec }) => ({ title, observation, startSec })),
  }
}

export const isValidHeight = (cm: number) => Number.isFinite(cm) && cm >= HEIGHT_MIN && cm <= HEIGHT_MAX

/** API があれば true。既存のジョブ API（GET /api/jobs が JSON 配列）で判定する。vite preview などは SPA の index.html を 200 で返すので中身で見る */
export async function archAvailable(signal?: AbortSignal): Promise<boolean> {
  try {
    const res = await fetch('/api/jobs', { signal, cache: 'no-store' })
    if (!res.ok) return false
    return Array.isArray(await res.json())
  } catch {
    return false
  }
}

export type JobState = 'queued' | 'running' | 'done' | 'failed'
const VIDEO_TYPES = ['video/mp4', 'video/quicktime', 'video/webm']
const JOB_ID = /^[a-z0-9-]{1,40}$/

export interface ArchJob {
  id: string
  state: JobState
  videoHash?: string
}

/** API ではない（Vite の HTML フォールバック等）。再試行しても変わらないので即あきらめる */
export class ArchNotApiError extends Error {
  constructor() {
    super('Mac の解析 API がありません')
    this.name = 'ArchNotApiError'
  }
}

export async function listArchJobs(signal: AbortSignal): Promise<ArchJob[]> {
  const response = await fetch('/api/jobs', { signal, cache: 'no-store' })
  if (!response.ok) throw new Error(`Mac でのジョブ一覧取得に失敗しました（${response.status}）`)
  const jobs: unknown = await response.json().catch(() => {
    throw new ArchNotApiError()
  })
  if (!Array.isArray(jobs)) throw new ArchNotApiError()
  return jobs.flatMap((job: { id?: unknown; state?: unknown; videoHash?: unknown } | null) => {
    if (typeof job?.id !== 'string' || !JOB_ID.test(job.id)) return []
    const state = job.state
    if (state !== 'queued' && state !== 'running' && state !== 'done' && state !== 'failed') return []
    const videoHash = typeof job.videoHash === 'string' && /^[a-f0-9]{64}$/.test(job.videoHash) ? job.videoHash : undefined
    return [{ id: job.id, state, videoHash }]
  })
}

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const t = setTimeout(resolve, ms)
    signal?.addEventListener('abort', () => {
      clearTimeout(t)
      reject(new DOMException('中止しました', 'AbortError'))
    })
  })

async function json(res: Response, what: string): Promise<unknown> {
  if (!res.ok) throw new Error(`Mac での${what}に失敗しました（${res.status}）`)
  try {
    return await res.json()
  } catch {
    throw new Error('Mac から読めない応答が返りました')
  }
}

/** 動画を POST /api/jobs に送り、受付番号を返す */
export async function submitArch(video: Blob, heightCm: number, signal?: AbortSignal): Promise<string> {
  if (!isValidHeight(heightCm)) throw new Error(`身長は ${HEIGHT_MIN}〜${HEIGHT_MAX} cm で入力してください`)
  // shortcut: 種類の分からない動画は mp4 として送る。Mac 側は中身を読むので拡張子だけの問題。困ったら端末で判定する
  const type = VIDEO_TYPES.includes(video.type) ? video.type : 'video/mp4'
  const created = await json(
    await fetch('/api/jobs', {
      method: 'POST',
      body: video,
      headers: { 'Content-Type': type, 'X-Crimb': '1', 'X-Crimb-Height-Cm': String(heightCm) },
      signal,
    }),
    '受付',
  )
  const id = (created as { id?: unknown } | null)?.id
  if (typeof id !== 'string' || !JOB_ID.test(id)) throw new Error('Mac から想定と違う受付番号が返りました')
  return id
}

/**
 * 動画をそのまま POST /api/jobs に送り、GET /api/jobs/<id> を待って、done なら /result を読む。
 * onStage には Mac 側の段名（ログの `== 段名`）を渡す
 */
export async function analyzeArch(
  video: Blob,
  heightCm: number,
  { signal, onStage, pollMs = 2000 }: { signal?: AbortSignal; onStage?: (state: JobState, stage: string) => void; pollMs?: number } = {},
): Promise<{ id: string; result: ArchResult }> {
  const id = await submitArch(video, heightCm, signal)
  for (;;) {
    const s = (await json(await fetch(`/api/jobs/${id}`, { signal, cache: 'no-store' }), '状態の確認')) as { state?: unknown; stage?: unknown } | null
    const state = s?.state
    const stage = typeof s?.stage === 'string' ? s.stage.slice(0, 200) : ''
    if (state !== 'queued' && state !== 'running' && state !== 'done' && state !== 'failed') throw new Error('Mac から想定と違う状態が返りました')
    onStage?.(state, stage)
    if (state === 'failed') throw new Error(`Mac での解析に失敗しました${stage ? `（${stage}）` : ''}`)
    if (state === 'done') break
    await sleep(pollMs, signal)
  }
  const body = await json(await fetch(`/api/jobs/${id}/result`, { signal, cache: 'no-store' }), '結果の取得')
  if (!isArchResult(body)) throw new Error('Mac から想定と違う形の結果が返りました')
  return { id, result: toArchResult(body) }
}

const HEIGHT_KEY = 'crimb:height-cm'
/** 前回入れた身長（端末の中だけに保存） */
export function loadHeight(): string {
  try {
    return localStorage.getItem(HEIGHT_KEY) ?? ''
  } catch {
    return ''
  }
}
export function saveHeight(cm: number): void {
  try {
    localStorage.setItem(HEIGHT_KEY, String(cm))
  } catch {
    // 保存できなくても次回入れ直すだけ
  }
}
