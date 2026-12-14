import { FilesetResolver, PoseLandmarker } from '@mediapipe/tasks-vision'

const local = (path: string) => new URL(path, document.baseURI).href

let instance: Promise<PoseLandmarker> | null = null

/** PoseLandmarker を 1 度だけ初期化（GPU → CPU の順に試す） */
export function getLandmarker(): Promise<PoseLandmarker> {
  instance ??= create().catch((e) => {
    instance = null
    throw e
  })
  return instance
}

async function create(): Promise<PoseLandmarker> {
  const wasm = local('mediapipe/wasm')
  const model = local('mediapipe/models/pose_landmarker_lite.task')
  const fileset = await FilesetResolver.forVisionTasks(wasm)
  const options = (delegate: 'GPU' | 'CPU') => ({
    baseOptions: { modelAssetPath: model, delegate },
    runningMode: 'VIDEO' as const,
    numPoses: 1,
    minPoseDetectionConfidence: 0.5,
    minPosePresenceConfidence: 0.5,
    minTrackingConfidence: 0.5,
  })
  try {
    return await PoseLandmarker.createFromOptions(fileset, options('GPU'))
  } catch {
    return PoseLandmarker.createFromOptions(fileset, options('CPU'))
  }
}
