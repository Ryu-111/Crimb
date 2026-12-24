import { useEffect, useMemo, useRef } from 'react'
import { Chart, LinearScale, LineElement, PointElement, Tooltip, type Chart as ChartInstance } from 'chart.js'
import { Line } from 'react-chartjs-2'

Chart.register(LinearScale, LineElement, PointElement, Tooltip)

export default function HipDistanceChart({ distances, fps, currentTime, onSeek }: {
  distances: (number | null)[]
  fps: number
  currentTime?: () => number
  onSeek?: (time: number) => void
}) {
  const chart = useRef<ChartInstance<'line', { x: number; y: number | null }[]>>(null)
  const reading = useRef<HTMLSpanElement>(null)
  const data = useMemo(() => ({
    datasets: [{
      label: '腰と壁の距離（推定）',
      data: distances.map((value, i) => ({ x: i / fps, y: value === null ? null : value * 100 })),
      borderColor: '#38bdf8',
      pointRadius: 1,
      borderWidth: 2,
      spanGaps: false,
    }],
  }), [distances, fps])
  const cursor = useMemo(() => ({
    id: 'video-position',
    afterDraw(instance: ChartInstance) {
      const { ctx, chartArea, scales } = instance
      const x = scales.x?.getPixelForValue(currentTime?.() ?? 0)
      if (x === undefined || x < chartArea.left || x > chartArea.right) return
      ctx.save()
      ctx.strokeStyle = '#fbbf24'
      ctx.lineWidth = 2
      ctx.beginPath()
      ctx.moveTo(x, chartArea.top)
      ctx.lineTo(x, chartArea.bottom)
      ctx.stroke()
      ctx.restore()
    },
  }), [currentTime])
  useEffect(() => {
    if (!currentTime) return
    let request = 0
    let previous = -1
    const sync = () => {
      const time = currentTime()
      if (time !== previous) {
        previous = time
        const distance = distances[Math.round(time * fps)]
        if (reading.current) {
          const value = distance == null ? '推定値なし' : `約 ${Math.round(distance * 100)} cm`
          reading.current.textContent = `${time.toFixed(1)} 秒 · ${value}`
        }
        chart.current?.draw()
      }
      request = requestAnimationFrame(sync)
    }
    sync()
    return () => cancelAnimationFrame(request)
  }, [currentTime, distances, fps])
  return (
    <section className="space-y-2 rounded-xl bg-slate-800/70 p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-2">
        <h3 className="font-semibold">腰と壁の距離（推定）</h3>
        <span ref={reading} className="text-sm font-semibold tabular-nums text-amber-300" />
      </div>
      <Line ref={chart} data={data} plugins={[cursor]} role="img" aria-label="腰と壁の推定距離の推移" options={{
        animation: false,
        onClick(event, _elements, instance) {
          const time = event.x == null ? undefined : instance.scales.x?.getValueForPixel(event.x)
          if (time !== undefined && Number.isFinite(time)) {
            onSeek?.(Math.min((distances.length - 1) / fps, Math.max(0, time)))
          }
        },
        normalized: true,
        parsing: false,
        scales: {
          x: { type: 'linear', min: 0, title: { display: true, text: '動画の時刻（秒）', color: '#cbd5e1' }, ticks: { color: '#cbd5e1' } },
          y: { beginAtZero: true, title: { display: true, text: '距離（cm）', color: '#cbd5e1' }, ticks: { color: '#cbd5e1' } },
        },
      }} />
      <p className="text-xs text-slate-400">タップした時刻に動画と3Dが移動します。黄色い線は再生位置、空白は推定値なし。</p>
    </section>
  )
}
