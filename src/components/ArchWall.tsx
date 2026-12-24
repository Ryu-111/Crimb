import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { LineSegments2 } from 'three/addons/lines/LineSegments2.js'
import { LineSegmentsGeometry } from 'three/addons/lines/LineSegmentsGeometry.js'
import { LineMaterial } from 'three/addons/lines/LineMaterial.js'
import { displayWall } from '../lib/displayWall'
import { contactColors, contactLimbs, formatVerticalLoad, type ArchWall as Wall, type WallBones } from '../lib/arch'
import { BONES, LIMB_TIPS } from './VideoOverlay'
import HipDistanceChart from './HipDistanceChart'
import LimbLoadDiagram from './LimbLoadDiagram'

/** Mac の Arch 解析が返した壁の三角形メッシュ。ドラッグで回転、ホイール・ピンチで拡大 */
export default function ArchWall({ wall, bones, currentTime, onSeek, textureBase }: { wall: Wall; bones?: WallBones; currentTime?: () => number; onSeek?: (time: number) => void; textureBase?: string }) {
  const host = useRef<HTMLDivElement>(null)
  const distanceOutput = useRef<HTMLOutputElement>(null)
  const distanceText = useRef('推定できません')
  const setCamera = useRef<(side: boolean) => void>(null)
  const [side, setSide] = useState(false)

  useEffect(() => {
    const el = host.current
    if (!el) return
    const renderer = new THREE.WebGLRenderer({ antialias: true })
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1))
    renderer.domElement.className = 'block h-full w-full touch-none'
    el.appendChild(renderer.domElement)
    const scene = new THREE.Scene()
    scene.background = new THREE.Color('#0f172a')
    scene.add(new THREE.HemisphereLight(0xffffff, 0x64748b, 1.35))
    const sun = new THREE.DirectionalLight(0xffffff, 1.2)
    sun.position.set(2, 2, 3)
    scene.add(sun)

    const cleaned = displayWall(wall, bones)
    const geo = new THREE.BufferGeometry()
    geo.setAttribute('position', new THREE.Float32BufferAttribute(cleaned.vertices.flat(), 3))
    geo.setIndex(cleaned.triangles.flat())
    if (cleaned.uv && cleaned.texture && textureBase) geo.setAttribute('uv', new THREE.Float32BufferAttribute(cleaned.uv.flatMap(([u, v]) => [u!, 1 - v!]), 2))
    // 単位や原点は Mac 側の都合なので、中心を原点に置き、最長辺を 2 にそろえる
    geo.computeBoundingBox()
    const box = geo.boundingBox ?? new THREE.Box3()
    const size = box.getSize(new THREE.Vector3())
    const scale = 2 / Math.max(1e-6, size.x, size.y, size.z)
    const center = box.getCenter(new THREE.Vector3())
    geo.translate(-center.x, -center.y, -center.z)
    // Mac の奥行きはカメラから遠いほど正。ビューでは遠いほど負にする。
    geo.scale(scale, scale, -scale)
    const indices = geo.getIndex()!
    for (let i = 0; i < indices.count; i += 3) {
      const second = indices.getX(i + 1)
      indices.setX(i + 1, indices.getX(i + 2))
      indices.setX(i + 2, second)
    }
    geo.computeVertexNormals()
    const material = new THREE.MeshStandardMaterial({ color: '#64748b', side: THREE.DoubleSide, flatShading: true })
    let texture: THREE.Texture | undefined
    let disposed = false
    if (geo.getAttribute('uv')) {
      // ホールドは元の色、壁は灰色に塗り分けた画像（同じジョブのフォルダ）
      new THREE.TextureLoader().load(`${textureBase}/${cleaned.texture}`, (loaded) => {
        if (disposed) return loaded.dispose()
        loaded.colorSpace = THREE.SRGBColorSpace
        texture = loaded
        material.map = loaded
        material.color.set('#ffffff')
        material.flatShading = false
        material.needsUpdate = true
      })
    }
    const mesh = new THREE.Mesh(geo, material)
    scene.add(mesh)
    const boneGeometry = new LineSegmentsGeometry()
    boneGeometry.setPositions(new Float32Array((BONES.length + LIMB_TIPS.length) * 6))
    const positions = boneGeometry.getAttribute('instanceStart') as THREE.InterleavedBufferAttribute
    const ends = boneGeometry.getAttribute('instanceEnd') as THREE.InterleavedBufferAttribute
    boneGeometry.instanceCount = 0
    const boneMaterial = new LineMaterial({ color: '#ffda72', linewidth: 3.5, depthTest: false, depthWrite: false })
    const skeleton = new LineSegments2(boneGeometry, boneMaterial)
    skeleton.frustumCulled = false
    skeleton.renderOrder = 1
    scene.add(skeleton)

    const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.01, 20)
    const view = { yaw: 0, pitch: 0, zoom: 1 }
    let aspect = 1
    let sidePreset = false
    const markers = Array.from({ length: bones?.contacts ? 4 : 0 }, (_, limb) => {
      const marker = document.createElement('span')
      marker.className = 'pointer-events-none absolute size-5 -translate-x-1/2 -translate-y-1/2 rounded-full border-[3px] ring-2 ring-slate-900'
      const color = contactColors[limb < 2 ? 0 : 1]
      marker.style.borderColor = color
      marker.style.backgroundColor = color + '66'
      const label = document.createElement('span')
      label.className = `absolute top-1/2 -translate-y-1/2 whitespace-nowrap rounded bg-slate-950 px-1 text-[11px] font-semibold leading-5 tabular-nums text-white ${limb % 2 === 0 ? 'right-full mr-1' : 'left-full ml-1'}`
      marker.appendChild(label)
      marker.dataset.contactMarker = ''
      marker.hidden = true
      el.appendChild(marker)
      return marker
    })
    let lastFrame = -1
    const draw = () => {
      const halfWidth = (sidePreset ? size.z : size.x) * scale / 2
      const halfHeight = Math.max(size.y * scale / 2, halfWidth / aspect, 0.1) * 1.17 / view.zoom
      camera.left = -halfHeight * aspect
      camera.right = halfHeight * aspect
      camera.top = halfHeight
      camera.bottom = -halfHeight
      camera.updateProjectionMatrix()
      const cy = Math.cos(view.pitch)
      camera.position.set(Math.sin(view.yaw) * cy * 4, Math.sin(view.pitch) * 4, Math.cos(view.yaw) * cy * 4)
      camera.lookAt(0, 0, 0)
      renderer.render(scene, camera)
      markers.forEach((marker, limb) => {
        const contact = bones?.contacts?.[lastFrame]?.[limb]
        const point = contact?.wall
        marker.hidden = !point
        if (!point) return
        const projected = new THREE.Vector3(point[0]!, point[1]!, point[2]!).sub(center).multiplyScalar(scale)
        projected.z *= -1
        projected.project(camera)
        marker.firstElementChild!.textContent = `${contactLimbs[limb]} ${formatVerticalLoad(contact?.verticalLoadBodyWeight)}${contact?.verticalLoadQuality === 'reference' ? ' 参考' : ''}`
        marker.style.left = (1 + projected.x) * 50 + '%'
        marker.style.top = (1 - projected.y) * 50 + '%'
      })
    }
    setCamera.current = (sideView) => {
      sidePreset = sideView
      view.yaw = sideView ? Math.PI / 2 : 0
      view.pitch = 0
      view.zoom = 1
      draw()
    }
    const canvas = renderer.domElement
    const pointers = new Map<number, PointerEvent>()
    let pinch0 = 0
    let zoom0 = 1
    const spread = () => {
      const [a, b] = [...pointers.values()] as [PointerEvent, PointerEvent]
      return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY)
    }
    const down = (e: PointerEvent) => {
      canvas.setPointerCapture(e.pointerId)
      pointers.set(e.pointerId, e)
      if (pointers.size === 2) [pinch0, zoom0] = [Math.max(1, spread()), view.zoom]
    }
    const move = (e: PointerEvent) => {
      const prev = pointers.get(e.pointerId)
      if (!prev) return
      pointers.set(e.pointerId, e)
      if (pointers.size === 2) view.zoom = Math.min(4, Math.max(0.5, zoom0 * spread() / pinch0))
      else {
        view.yaw -= (e.clientX - prev.clientX) * 0.01
        view.pitch = Math.min(1.4, Math.max(-1.4, view.pitch + (e.clientY - prev.clientY) * 0.01))
      }
      draw()
    }
    const up = (e: PointerEvent) => pointers.delete(e.pointerId)
    const wheel = (e: WheelEvent) => {
      e.preventDefault()
      view.zoom = Math.min(4, Math.max(0.5, view.zoom * Math.exp(-e.deltaY * 0.001)))
      draw()
    }
    canvas.addEventListener('pointerdown', down)
    canvas.addEventListener('pointermove', move)
    canvas.addEventListener('pointerup', up)
    canvas.addEventListener('pointercancel', up)
    canvas.addEventListener('wheel', wheel, { passive: false })
    const ro = new ResizeObserver(() => {
      const r = el.getBoundingClientRect()
      renderer.setSize(r.width, r.height, false)
      aspect = Math.max(1, r.width) / Math.max(1, r.height)
      draw()
    })
    ro.observe(el)
    let animation = 0
    if (bones && currentTime) {
      const sync = () => {
        const index = Math.round(currentTime() * bones.fps)
        if (index !== lastFrame) {
          lastFrame = index
          const frame = bones.frames[index]
          let count = 0
          // 指先・つま先は接触しているときだけ（その位置が接触点）
          const tips = LIMB_TIPS.filter((_, limb) => bones.contacts?.[index]?.[limb]?.wall)
          for (const [a, b] of [...BONES, ...tips]) {
            const from = frame?.[a]
            const to = frame?.[b]
            if (!from || !to) continue
            positions.setXYZ(count, (from[0]! - center.x) * scale, (from[1]! - center.y) * scale, (center.z - from[2]!) * scale)
            ends.setXYZ(count, (to[0]! - center.x) * scale, (to[1]! - center.y) * scale, (center.z - to[2]!) * scale)
            count++
          }
          positions.needsUpdate = true
          boneGeometry.instanceCount = count
          el.dataset.boneFrame = String(index)
          const gap = bones.hipDistanceM?.[index]
          distanceText.current = gap == null ? '推定できません' : `約 ${Math.round(gap * 20) * 5} cm`
          if (distanceOutput.current) distanceOutput.current.textContent = distanceText.current
          draw()
        }
        animation = requestAnimationFrame(sync)
      }
      sync()
    }
    return () => {
      setCamera.current = null
      cancelAnimationFrame(animation)
      ro.disconnect()
      boneGeometry.dispose()
      boneMaterial.dispose()
      geo.dispose()
      disposed = true
      mesh.material.dispose()
      texture?.dispose()
      renderer.dispose()
      markers.forEach((marker) => marker.remove())
      canvas.remove()
    }
  }, [wall, bones, currentTime, textureBase])

  return (
    <div className="space-y-2">
      <div className="flex gap-2" aria-label="3Dの視点">
        {([false, true] as const).map((sideView) => (
          <button
            key={String(sideView)}
            type="button"
            aria-pressed={side === sideView}
            className="min-h-11 rounded-lg bg-slate-800 px-4 text-sm aria-pressed:bg-accent aria-pressed:text-slate-950"
            onClick={() => {
              setSide(sideView)
              setCamera.current?.(sideView)
            }}
          >
            {sideView ? '横から見る' : '全体を見る'}
          </button>
        ))}
      </div>
      {bones?.contacts && <p className="text-sm text-slate-200">
        推定接触 <span className="text-[#34f5ba]">● 手</span> <span className="text-[#ff64bd]">● 足</span>
      </p>}
      {bones && <p className="text-xs text-amber-300">黄色の線は動画と同期する推定骨格です。</p>}
      {side && bones && <p className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 rounded-lg bg-slate-800/70 px-3 py-2 text-sm text-slate-300">
        <span>腰の中心から壁まで（推定）</span>
        <output aria-live="off" className="font-semibold tabular-nums text-slate-50" ref={(element) => {
          distanceOutput.current = element
          if (element) element.textContent = distanceText.current
        }} />
      </p>}
    <div
      ref={host}
      data-testid="arch-wall"
      className="relative aspect-[4/3] w-full overflow-hidden rounded-xl bg-slate-900"
      role="img"
      aria-label={`Mac で解析した壁の 3D 表示（三角形 ${wall.triangles.length} 枚）。ドラッグで回転、ピンチで拡大`}
    />
      {bones?.contacts && <LimbLoadDiagram contacts={bones.contacts} fps={bones.fps} currentTime={currentTime} onSeek={onSeek} />}
      {side && bones?.hipDistanceM?.some((distance) => distance !== null) && (
        <HipDistanceChart distances={bones.hipDistanceM} fps={bones.fps} currentTime={currentTime} onSeek={onSeek} />
      )}
    </div>
  )
}
