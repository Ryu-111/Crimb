import { HEIGHT_MAX, HEIGHT_MIN } from '../lib/arch'

export default function HeightField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <label className="block text-sm">
      身長（cm）
      <input
        type="number"
        inputMode="numeric"
        min={HEIGHT_MIN}
        max={HEIGHT_MAX}
        placeholder="例: 168"
        className="mt-1 block min-h-11 w-full rounded-lg bg-slate-800 px-3"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  )
}
