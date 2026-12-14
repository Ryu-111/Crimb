import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'

// MediaPipe Tasks Vision 1.2.3（package.json で固定）。更新時は送信経路を再確認するまで配信しない。
export function localVision() {
  const source = readFileSync(new URL('../node_modules/@mediapipe/tasks-vision/vision_bundle.mjs', import.meta.url), 'utf8')
  const digest = createHash('sha256').update(source).digest('hex')
  const start = source.indexOf('xh=class{')
  const end = source.indexOf(';class Rh{', start)
  if (digest !== 'fb0c02c296f44ce0cc324ba16bd646d8773eb4a7847db4019cc4d0430db7a9b5' || start < 0 || end <= start) {
    throw new Error('未確認の MediaPipe バンドルです。ログ送信処理を確認してください。')
  }
  // キュー、送信タイマー、終了時の送信をまとめて除去。呼び出し側の push は何も保存しない。
  const code = source.slice(0, start) + 'xh=class{constructor(){this.i={push(){}}}flush(){}close(){}}' + source.slice(end)
  if (code.includes('odml.pa.googleapis.com')) throw new Error('MediaPipe の外部通信先が残っています')
  return '/*! MediaPipe Tasks Vision 1.2.3 — modified by Crimb to remove telemetry */\n' + code
}
