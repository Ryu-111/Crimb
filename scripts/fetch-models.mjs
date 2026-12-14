// MediaPipe の wasm とポーズ推定モデルを public/mediapipe/ に、onnxruntime-web の wasm を public/ort/ に配置する。
// wasm は node_modules からコピー、モデルはダウンロード（実行時は同梱分だけを使用）。
import { copyFile, mkdir, stat, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const wasmSrc = join(root, 'node_modules/@mediapipe/tasks-vision/wasm')
const outDir = join(root, 'public/mediapipe')
const MODEL_URL =
  'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task'

async function exists(p) {
  try {
    return (await stat(p)).size > 0
  } catch {
    return false
  }
}

await mkdir(join(outDir, 'wasm'), { recursive: true })
await mkdir(join(outDir, 'models'), { recursive: true })

// FilesetResolver.forVisionTasks(wasm) が読むのはこの 2 つだけ（1.2 系で nosimd 版は同梱されなくなった）
for (const f of ['vision_wasm_internal.js', 'vision_wasm_internal.wasm']) {
  await copyFile(join(wasmSrc, f), join(outDir, 'wasm', f))
}
console.log('[fetch-models] wasm copied')

// onnxruntime-web の wasm。バンドルに入れると、複数スレッドのときに Worker がアプリ本体を読んで落ちるので別ファイルで配る（src/pose/threads.ts）
const ortSrc = join(root, 'node_modules/onnxruntime-web/dist')
await mkdir(join(root, 'public/ort'), { recursive: true })
for (const f of ['ort-wasm-simd-threaded.mjs', 'ort-wasm-simd-threaded.wasm']) {
  await copyFile(join(ortSrc, f), join(root, 'public/ort', f))
}

const modelPath = join(outDir, 'models/pose_landmarker_lite.task')
if (await exists(modelPath)) {
  console.log('[fetch-models] model already present')
} else {
  try {
    const res = await fetch(MODEL_URL)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    await writeFile(modelPath, Buffer.from(await res.arrayBuffer()))
    console.log('[fetch-models] model downloaded')
  } catch (e) {
    throw new Error(`[fetch-models] model download failed (${e.message})`)
  }
}
