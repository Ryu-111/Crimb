/**
 * onnxruntime-web の wasm のスレッド数。複数スレッドには SharedArrayBuffer、つまり cross-origin isolation（COOP/COEP）が要る。
 * GitHub Pages は COOP/COEP を付けられないので 1。server/（crimb-serve）から開くと付くので、CPU の数（上限 4）まで使う
 */
export function wasmThreads(isolated = globalThis.crossOriginIsolated === true, cores = globalThis.navigator?.hardwareConcurrency ?? 1): number {
  return isolated ? Math.max(1, Math.min(4, cores)) : 1
}

/** onnxruntime-web の設定。wasm と、スレッド用 Worker が読む .mjs は public/ort/ から（scripts/fetch-models.mjs が置く） */
export function configureOrt(env: { wasm: { numThreads?: number; wasmPaths?: unknown } }, base: string): void {
  env.wasm.numThreads = wasmThreads()
  env.wasm.wasmPaths = new URL('ort/', base).href
}
