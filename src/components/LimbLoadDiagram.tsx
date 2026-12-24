import { useEffect, useMemo, useState } from 'react'
import { contactColors, contactLimbs, formatVerticalLoad, type WallBones } from '../lib/arch'

export default function LimbLoadDiagram({ contacts, fps, currentTime, onSeek }: {
  contacts: NonNullable<WallBones['contacts']>
  fps: number
  currentTime?: () => number
  onSeek?: (time: number) => void
}) {
  const [index, setIndex] = useState(0)
  useEffect(() => {
    if (!currentTime) return
    let request = 0
    let previous = -1
    const sync = () => {
      const index = Math.round(currentTime() * fps)
      if (index !== previous) {
        previous = index
        setIndex(index)
      }
      request = requestAnimationFrame(sync)
    }
    request = requestAnimationFrame(sync)
    return () => cancelAnimationFrame(request)
  }, [currentTime, fps])

  const runs = useMemo(() => {
    const result: { start: number; end: number; reference: boolean }[] = []
    contacts.forEach((row, frame) => {
      const estimates = row.filter((point) => point?.verticalLoadBodyWeight != null)
      if (!estimates.length) return
      const reference = estimates.every((point) => point?.verticalLoadQuality === 'reference')
      const last = result.at(-1)
      if (last && last.end === frame && last.reference === reference) last.end = frame + 1
      else result.push({ start: frame, end: frame + 1, reference })
    })
    return result
  }, [contacts])
  const missingRuns = useMemo(() => {
    const result: { start: number; end: number }[] = []
    contacts.forEach((row, frame) => {
      if (!row.some((point) => point != null)) return
      if (row.some((point) => point?.verticalLoadBodyWeight != null)) return
      const last = result.at(-1)
      if (last && last.end === frame) last.end = frame + 1
      else result.push({ start: frame, end: frame + 1 })
    })
    return result
  }, [contacts])
  const next = runs.find(({ start }) => start > index) ?? runs[0]
  const lastIndex = Math.max(1, contacts.length - 1)
  const values = contacts[index]
  const estimated = (values ?? []).filter((point) => point?.verticalLoadBodyWeight != null)
  let quality = ''
  let qualityClass = ''
  if (estimated.length) {
    const reference = estimated.every((point) => point?.verticalLoadQuality === 'reference')
    quality = reference ? '参考' : '推定'
    qualityClass = reference ? 'bg-amber-400/20 text-amber-300' : 'bg-sky-400/20 text-sky-300'
  }

  return (
    <section aria-label="手足の荷重配分" className="space-y-2 rounded-xl bg-slate-800/70 p-3">
      <div className="flex flex-wrap items-center justify-between gap-x-2">
        <h3 className="font-semibold">手足の荷重配分（推定）</h3>
        {next !== undefined && onSeek && (
          <button type="button" className="min-h-11 rounded-lg bg-slate-700 px-3 text-sm font-semibold"
            onClick={() => onSeek(next.start / fps)}>
            次の推定場面
          </button>
        )}
      </div>
      {runs.length > 0 ? (
        <div className="rounded-lg bg-slate-900 p-2">
          <div className="flex justify-between text-xs tabular-nums text-slate-300">
            <span>0 秒</span>
            <span className="flex items-center gap-1.5">
              <span className="font-semibold text-white">{(index / fps).toFixed(1)} 秒</span>
              {quality && <span className={`rounded px-1 py-0.5 text-[10px] font-semibold ${qualityClass}`}>{quality}</span>}
            </span>
            <span>{(lastIndex / fps).toFixed(1)} 秒</span>
          </div>
          <div className="relative h-11">
            <div aria-hidden="true" className="absolute inset-x-0 top-4 h-3 overflow-hidden rounded-full bg-slate-700">
              {missingRuns.map(({ start, end }) => (
                <span key={`missing-${start}`} className="absolute inset-y-0 min-w-px bg-slate-600"
                  style={{ left: `${100 * start / contacts.length}%`, width: `${100 * (end - start) / contacts.length}%` }} />
              ))}
              {runs.map(({ start, end, reference }) => (
                <span key={start} className={`absolute inset-y-0 min-w-px ${reference ? 'bg-amber-400' : 'bg-sky-400'}`}
                  style={{ left: `${100 * start / contacts.length}%`, width: `${100 * (end - start) / contacts.length}%` }} />
              ))}
            </div>
            <input type="range" min={0} max={lastIndex} value={Math.min(index, lastIndex)} disabled={!onSeek}
              aria-label="荷重タイムライン" aria-valuetext={`${(index / fps).toFixed(1)} 秒`}
              className="absolute inset-0 m-0 w-full appearance-none bg-transparent focus-visible:outline-accent [&::-moz-range-thumb]:h-5 [&::-moz-range-thumb]:w-2 [&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:border-0 [&::-moz-range-thumb]:bg-white [&::-webkit-slider-thumb]:h-5 [&::-webkit-slider-thumb]:w-2 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-white"
              onChange={(event) => onSeek?.(Number(event.currentTarget.value) / fps)} />
          </div>
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-300">
            <span className="text-sky-300">● 推定</span>
            <span className="text-amber-300">● 参考</span>
            <span className="text-slate-500">○ 接触なし</span>
            <span className="text-slate-400">● 推定値なし</span>
          </p>
        </div>
      ) : <p className="text-sm text-slate-300">この動画には荷重を推定できた場面がありません。</p>}
      <div className="grid grid-cols-2 gap-2">
        {contactLimbs.map((label, limb) => {
          const point = values?.[limb]
          const value = point?.verticalLoadBodyWeight
          const reference = value != null && point?.verticalLoadQuality === 'reference'
          return (
            <div key={label} className="rounded-lg bg-slate-900 p-2.5">
              <div className="flex items-center justify-between gap-1">
                <span className="text-sm text-slate-300">{label}</span>
                <span className="font-semibold tabular-nums text-slate-100">{formatVerticalLoad(value)}</span>
              </div>
              {reference && <p className="text-xs text-amber-300">参考値</p>}
              {value == null && <p className="text-xs text-slate-500">{point ? '推定値なし' : '接触なし'}</p>}
              <div aria-hidden="true" className="relative mt-1.5 h-1.5 overflow-hidden rounded-full bg-slate-700">
                {value != null && <div className="absolute inset-y-0 rounded-full" style={{
                  backgroundColor: contactColors[limb < 2 ? 0 : 1],
                  width: `${Math.min(50, Math.abs(value) * 50)}%`,
                  ...(value < 0 ? { right: '50%' } : { left: '50%' }),
                }} />}
                <span className="absolute inset-y-0 left-1/2 w-px bg-slate-400" />
              </div>
            </div>
          )
        })}
      </div>
      <p className="text-xs text-slate-400">鉛直方向の力を体重に対する割合で表示。左は下向き、右は上向き。— は推定値なし、接点がない手足は接触なし。</p>
    </section>
  )
}
