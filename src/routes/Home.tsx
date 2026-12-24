import { useEffect, useState } from 'react'
import { useLiveQuery } from 'dexie-react-hooks'
import { Link } from 'react-router-dom'
import { db } from '../db/db'
import { formatDate } from '../lib/format'
import Thumb from '../components/Thumb'
import { GRADES } from '../components/MetaFields'
import { ArchNotApiError, listArchJobs } from '../lib/arch'

const jobSeconds = (id: string) => Number(/^(\d{1,10})-/.exec(id)?.[1] ?? 0)
const jobDate = (id: string) => {
  const seconds = /^(\d{1,10})-/.exec(id)?.[1]
  return seconds ? formatDate(Number(seconds) * 1000) : ''
}

export default function Home() {
  const records = useLiveQuery(() => db.sessions.orderBy('createdAt').reverse().toArray(), [])
  const [macJobs, setMacJobs] = useState<Awaited<ReturnType<typeof listArchJobs>>>([])
  const [generation, setGeneration] = useState(0)
  const [loadFailed, setLoadFailed] = useState(false)
  useEffect(() => {
    const request = new AbortController()
    let timer: ReturnType<typeof setTimeout> | undefined
    let failures = 0
    const load = async () => {
      try {
        const jobs = await listArchJobs(request.signal)
        if (request.signal.aborted) return
        failures = 0
        setLoadFailed(false)
        setMacJobs(jobs)
        if (jobs.some((job) => job.state === 'queued' || job.state === 'running')) timer = setTimeout(load, 3000)
      } catch (error) {
        if (request.signal.aborted || error instanceof ArchNotApiError) return
        failures += 1
        if (failures >= 3) {
          setLoadFailed(true)
          return
        }
        timer = setTimeout(load, 3000)
      }
    }
    void load()
    return () => {
      request.abort()
      if (timer) clearTimeout(timer)
    }
  }, [generation])
  const hashes = new Map(macJobs.map((job) => [job.id, job.videoHash]))
  const seenCompleted = new Set<string>()
  function firstResult(id: string | undefined, hash?: string) {
    if (!id) return true
    const key = hash ?? id
    if (seenCompleted.has(key)) return false
    seenCompleted.add(key)
    return true
  }
  const sessions = records?.filter((record) => firstResult(record.archJobId, hashes.get(record.archJobId ?? '')))
  const macResults = macJobs.filter((job) => job.state === 'done' && firstResult(job.id, job.videoHash))
  const doneAt = new Map<string, number>()
  for (const job of macJobs) {
    if (job.state !== 'done') continue
    const key = job.videoHash ?? job.id
    const at = jobSeconds(job.id)
    const prev = doneAt.get(key)
    if (prev === undefined || at > prev) doneAt.set(key, at)
  }
  const seenPending = new Set<string>()
  const activeJobs = macJobs.filter((job) => {
    if (job.state === 'done') return false
    const key = job.videoHash ?? job.id
    if (seenPending.has(key)) return false
    seenPending.add(key)
    if (job.state === 'failed') {
      const successAt = doneAt.get(key)
      if (successAt !== undefined && successAt > jobSeconds(job.id)) return false
    }
    return true
  })
  const [q, setQ] = useState('')
  const [grade, setGrade] = useState('')
  const [sent, setSent] = useState('')
  const shown = sessions?.filter(
    (s) =>
      s.problemName.toLowerCase().includes(q.trim().toLowerCase()) &&
      (!grade || s.grade === grade) &&
      (!sent || String(s.sent) === sent),
  )
  return (
    <section>
      <h1 className="mb-4 text-2xl font-bold">Crimb</h1>
      <Link to="/new" className="mb-6 block rounded-xl bg-accent py-4 text-center text-lg font-bold text-slate-950">
        ＋ 動画を解析する
      </Link>
      {activeJobs.length > 0 && (
        <section className="mb-6">
          <h2 className="mb-2 text-sm text-slate-400">解析の状況</h2>
          <ul className="space-y-2">
            {activeJobs.map(({ id, state }) => {
              const label = state === 'queued' ? '順番待ち' : state === 'running' ? 'Mac で解析中' : '解析失敗'
              const date = jobDate(id)
              return (
                <li key={id}>
                  <div className="flex min-h-11 items-center justify-between gap-x-3 rounded-lg bg-slate-800/70 px-3 py-2">
                    <span>{label}</span>
                    {date && <span className="text-xs text-slate-400">{date}</span>}
                  </div>
                </li>
              )
            })}
          </ul>
        </section>
      )}
      {loadFailed && (
        <button
          type="button"
          className="mb-4 rounded-lg bg-slate-800 px-3 py-2 text-sm text-slate-300"
          onClick={() => {
            setLoadFailed(false)
            setGeneration((value) => value + 1)
          }}
        >
          Mac の解析状況を再読み込み
        </button>
      )}
      <h2 className="mb-2 text-sm text-slate-400">これまでの登り</h2>
      {sessions?.length === 0 && macResults.length === 0 && activeJobs.length === 0 && (
        <p className="rounded-lg bg-slate-800/50 p-4 text-sm text-slate-400">
          まだ記録がありません。登っている様子を撮影して解析してみましょう。
        </p>
      )}
      {!!sessions?.length && (
        <div className="mb-3 grid grid-cols-[1fr_auto_auto] gap-2 text-sm">
          <input
            type="search"
            aria-label="課題名で検索"
            placeholder="課題名で検索"
            className="min-h-11 min-w-0 rounded-lg bg-slate-800 p-2"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <select aria-label="グレード" className="min-h-11 rounded-lg bg-slate-800 p-2" value={grade} onChange={(e) => setGrade(e.target.value)}>
            <option value="">全グレード</option>
            {GRADES.map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
          <select aria-label="結果" className="min-h-11 rounded-lg bg-slate-800 p-2" value={sent} onChange={(e) => setSent(e.target.value)}>
            <option value="">全結果</option>
            <option value="true">完登</option>
            <option value="false">トライ</option>
          </select>
        </div>
      )}
      {sessions?.length !== 0 && shown?.length === 0 && <p className="text-sm text-slate-400">条件に合う記録がありません</p>}
      <ul className="space-y-2" data-testid="session-list">
        {shown?.map((s) => (
          <li key={s.id}>
            <Link to={`/session/${s.id}`} className="flex items-center gap-3 rounded-lg bg-slate-800/70 p-2">
              <Thumb blob={s.thumbnail} />
              <div className="min-w-0 flex-1">
                <div className="truncate font-semibold">{s.problemName || '無題の課題'}</div>
                <div className="text-xs text-slate-400">
                  {s.grade} {s.wallAngle} ・ {formatDate(s.createdAt)}
                </div>
              </div>
              <span className={`text-xs font-bold ${s.sent ? 'text-lime-400' : 'text-slate-400'}`}>
                {s.sent ? '完登' : 'トライ'}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {sessions && macResults.length > 0 && (
        <section className="mt-4">
          <h2 className="mb-2 text-sm text-slate-400">Mac に保存した解析結果</h2>
          <ul className="space-y-2">
            {macResults.map(({ id }) => {
              const date = jobDate(id)
              return (
                <li key={id}>
                  <Link to={`/mac-result/${id}`} className="flex min-h-11 flex-wrap items-center justify-between gap-x-3 rounded-lg bg-slate-800/70 px-3 py-2">
                    <span>動画・3D・助言を見る</span>
                    {date && <span className="text-xs text-slate-400">{date}</span>}
                  </Link>
                </li>
              )
            })}
          </ul>
        </section>
      )}
    </section>
  )
}
