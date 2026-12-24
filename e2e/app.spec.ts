import { expect, test } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import { readFile } from 'node:fs/promises'

const video = fileURLToPath(new URL('./fixtures/no-person.webm', import.meta.url))

test('opens a Mac result directly and seeks the stored video without uploading', async ({ page }) => {
  const posts: string[] = []
  page.on('request', (request) => {
    if (request.method() === 'POST') posts.push(request.url())
  })
  await page.route('**/api/jobs', (route) => route.fulfill({
    json: [
      { id: 'test-1', state: 'done', videoHash: 'a'.repeat(64) },
      { id: 'test-old', state: 'done', videoHash: 'a'.repeat(64) },
      { id: 'test-2', state: 'failed' },
    ],
  }))
  await page.route('**/jobs/test-1/bones.json', (route) => route.fulfill({
    json: { fps: 1, width: 320, height: 240, frames: [{ t: 0, lm: Array.from({ length: 33 }, (_, i) => ({ x: (i % 7) / 7, y: i / 33, v: 1 })) }] },
  }))
  await page.route('**/jobs/test-1/wall-bones.json', (route) => route.fulfill({
    json: { fps: 2, contacts: [[null, null, null, null], [{ video: [0.5, 0.5], wall: [0.5, 0.5, 0], verticalLoadBodyWeight: 0.45 }, null, { video: [0.55, 0.8], wall: [0.55, 0.15, 0], verticalLoadBodyWeight: null }, { video: [0.6, 0.7], wall: null, verticalLoadBodyWeight: 0.55, verticalLoadQuality: 'reference' }]], hipDistanceM: [null, 0.32], frames: [0, 1].map((offset) => Array.from({ length: 33 }, (_, i) => [i / 33, offset / 4, 0])) },
  }))
  await page.route('**/api/jobs/test-1/result', (route) => route.fulfill({
    json: {
      wall: { vertices: [[0, 0, 0], [1, 0, 0], [0, 1, 0]], triangles: [[0, 1, 2]] },
      advice: [{ title: '足の位置を確認', observation: '動画を見直す', startSec: 0.5 }],
    },
  }))
  const bytes = await readFile(video)
  await page.route('**/jobs/test-1/input.*', (route) => {
    if (!route.request().url().endsWith('.webm')) return route.fulfill({ status: 404 })
    const offset = Number(route.request().headers()['range']?.match(/^bytes=(\d+)-/)?.[1] ?? 0)
    return route.fulfill({
      status: 206,
      contentType: 'video/webm',
      headers: { 'accept-ranges': 'bytes', 'content-range': `bytes ${offset}-${bytes.length - 1}/${bytes.length}` },
      body: bytes.subarray(offset),
    })
  })
  await page.goto('./')
  await expect(page.getByRole('link', { name: /動画・3D・助言を見る/ })).toHaveCount(1)
  await page.getByRole('link', { name: /動画・3D・助言を見る/ }).click()
  await expect(page).toHaveURL(/#\/mac-result\/test-1$/)
  await expect(page.getByRole('img', { name: /壁の 3D 表示/ })).toBeVisible()
  await expect(page.getByTestId('pose-overlay')).toBeVisible()
  await expect(page.getByTestId('arch-wall')).toHaveAttribute('data-bone-frame', '0')
  const side = page.getByRole('button', { name: '横から見る' })
  await side.click()
  await expect(side).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByText('推定できません')).toBeVisible()
  await page.getByRole('button', { name: /0.5秒の場面を見る/ }).click()
  await expect.poll(() => page.locator('video').evaluate((element) => element.currentTime)).toBeCloseTo(0.5, 1)
  await expect(page.getByTestId('arch-wall')).toHaveAttribute('data-bone-frame', '1')
  await expect(page.getByText('約 30 cm')).toBeVisible()
  const markers = page.getByTestId('arch-wall').locator('[data-contact-marker]:visible')
  await expect(markers).toHaveCount(2)
  await expect(markers.filter({ hasText: '左手 +45%' })).toBeVisible()
  await expect(markers.filter({ hasText: '左足 —' })).toBeVisible()
  const loadDiagram = page.getByRole('region', { name: '手足の荷重配分' })
  await expect(loadDiagram.getByText('+45%', { exact: true })).toBeVisible()
  await expect(loadDiagram.getByText('—', { exact: true })).toHaveCount(2)
  await expect(loadDiagram.getByText('+55%', { exact: true })).toBeVisible()
  await expect(loadDiagram.getByText('参考値', { exact: true })).toBeVisible()
  const loadTimeline = loadDiagram.getByRole('slider', { name: '荷重タイムライン' })
  await loadTimeline.fill('0')
  await expect(page.getByTestId('arch-wall')).toHaveAttribute('data-bone-frame', '0')
  await loadTimeline.fill('1')
  await expect(page.getByTestId('arch-wall')).toHaveAttribute('data-bone-frame', '1')
  const hasHandMarker = () => page.getByTestId('pose-overlay').evaluate((element) => {
    const canvas = element as unknown as {
      width: number
      height: number
      getContext(type: string): { getImageData(...args: number[]): { data: Uint8ClampedArray } }
    }
    const pixels = canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height).data
    return pixels.some((value, i) => i % 4 === 0 && value === 52 && pixels[i + 1] === 245 && pixels[i + 2] === 186)
  })
  await expect.poll(hasHandMarker).toBe(true)
  const chart = page.getByRole('img', { name: '腰と壁の推定距離の推移' })
  const bounds = await chart.boundingBox()
  expect(bounds).not.toBeNull()
  await chart.tap({ position: { x: bounds!.width * 0.25, y: bounds!.height * 0.5 } })
  await expect.poll(() => page.locator('video').evaluate((element) => element.currentTime)).toBeLessThan(0.25)
  await expect(page.getByTestId('arch-wall')).toHaveAttribute('data-bone-frame', '0')
  await expect(markers).toHaveCount(0)
  await expect(loadDiagram.getByText('—', { exact: true })).toHaveCount(4)
  await expect.poll(hasHandMarker).toBe(false)
  const wallCanvas = page.getByTestId('arch-wall').locator('canvas')
  const captureWall = async () => {
    await wallCanvas.evaluate((canvas) => canvas.scrollIntoView({ block: 'center' }))
    return wallCanvas.screenshot()
  }
  const sideImage = await captureWall()
  await page.getByRole('button', { name: '全体を見る' }).click()
  expect((await captureWall()).equals(sideImage)).toBe(false)
  await side.click()
  expect((await captureWall()).equals(sideImage)).toBe(true)
  const play = page.getByRole('button', { name: '再生', exact: true })
  await expect(play).toBeInViewport()
  await play.tap()
  await expect.poll(() => page.locator('video').evaluate((element) => element.currentTime)).toBeGreaterThan(0.3)
  await page.getByRole('button', { name: '一時停止', exact: true }).tap()
  await expect.poll(() => page.locator('video').evaluate((element) => element.paused)).toBe(true)
  const pausedAt = await page.locator('video').evaluate((element) => element.currentTime)
  await expect(page.getByTestId('arch-wall')).toHaveAttribute('data-bone-frame', String(Math.round(pausedAt * 2)))
  const nextLoad = loadDiagram.getByRole('button', { name: '次の推定場面' })
  await chart.tap({ position: { x: bounds!.width * 0.25, y: bounds!.height * 0.5 } })
  await expect(loadDiagram.getByText('—', { exact: true })).toHaveCount(4)
  await nextLoad.tap()
  await expect(page.getByTestId('arch-wall')).toHaveAttribute('data-bone-frame', '1')
  await expect(loadDiagram.getByText('+45%', { exact: true })).toBeVisible()
  await expect.poll(() => page.locator('video').evaluate((element) => element.currentTime)).toBeCloseTo(0.5, 1)
  expect(posts).toEqual([])
})

test('home shows the empty state and navigation', async ({ page }, info) => {
  await page.goto('./')
  await expect(page.getByRole('heading', { name: 'Crimb' })).toBeVisible()
  await expect(page.getByText('まだ記録がありません')).toBeVisible()
  await page.screenshot({ path: info.outputPath('home.png') })
  await page.getByRole('link', { name: '成長' }).click()
  await expect(page.getByRole('heading', { name: '成長' })).toBeVisible()
  await page.getByRole('link', { name: '設定' }).click()
  await expect(page.getByRole('heading', { name: '設定' })).toBeVisible()
})

test('analyze a video, save it and see it in history', async ({ page }, info) => {
  const thirdParty: string[] = []
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.protocol.startsWith('http') && url.origin !== new URL(page.url()).origin && !request.isNavigationRequest()) {
      thirdParty.push(url.hostname)
    }
  })
  await page.goto('./#/new')
  await expect(page.locator('meta[http-equiv="Content-Security-Policy"]')).toHaveAttribute('content', /connect-src 'self' blob: data:/)
  await page.getByPlaceholder('例: 黄色テープ 3番').fill('E2E 課題')
  await page.getByTestId('video-input').setInputFiles(video)
  await page.getByRole('button', { name: '解析スタート' }).click()

  // 人が映っていないので全身チェックの警告が出る
  await page.getByRole('button', { name: 'このまま解析' }).click({ timeout: 60_000 })

  // 人が映っていない動画なので「撮影条件」の改善案が出る
  await expect(page.getByText('撮影条件を見直しましょう')).toBeVisible({ timeout: 180_000 })
  await page.screenshot({ path: info.outputPath('result.png'), fullPage: true })

  // 課題の 3D 表示: 壁の写真をタップすると、ホールドが見つかれば 3D、見つからなければ案内が出る
  await expect(page.getByRole('heading', { name: '課題を 3D で見る' })).toBeVisible()
  // 壁の写真に使うコマを変えると、写真が差し替わる
  const photo = page.getByTestId('route-frame')
  const first = await photo.getAttribute('src', { timeout: 30_000 })
  await page.getByTestId('route-frame-time').fill('1')
  await expect(page.getByText('壁の写真に使うコマ（1.0 秒）')).toBeVisible()
  await expect(photo).not.toHaveAttribute('src', first!)
  await photo.click()
  await expect(page.getByRole('img', { name: /課題の 3D 表示/ }).or(page.getByRole('alert'))).toBeVisible({ timeout: 30_000 })
  await page.getByRole('button', { name: '記録を保存' }).click()
  await expect(page).toHaveURL(/#\/session\/\d+/)

  await page.getByRole('link', { name: '履歴' }).click()
  await expect(page.getByTestId('session-list').getByText('E2E 課題')).toBeVisible()
  await page.screenshot({ path: info.outputPath('history.png') })
  expect(thirdParty).toEqual([])
})

test('send a video to Mac and follow the job until its result link appears', async ({ page }) => {
  let posted = false
  let done = false
  const heights: (string | undefined)[] = []
  await page.route('**/api/jobs', (route) => {
    if (route.request().method() === 'POST') {
      posted = true
      heights.push(route.request().headers()['x-crimb-height-cm'])
      return route.fulfill({ json: { id: 'test-job' } })
    }
    return route.fulfill({
      json: posted ? [{ id: 'test-job', state: done ? 'done' : 'running' }] : [],
    })
  })
  await page.goto('./#/new')
  await page.getByTestId('video-input').setInputFiles(video)
  await page.getByLabel('身長（cm）').fill('170')
  await page.getByRole('button', { name: 'Mac に送って解析' }).click()
  await expect(page.getByText('Mac で解析中')).toBeVisible()
  await page.reload()
  await expect(page.getByText('Mac で解析中')).toBeVisible()
  done = true
  await expect(page.locator('a[href="#/mac-result/test-job"]')).toBeVisible({ timeout: 10_000 })
  expect(heights).toEqual(['170'])
})

test('mac result without a track loads the preview source and never requests the input', async ({ page }) => {
  const inputRequests: string[] = []
  page.on('request', (request) => {
    if (request.url().includes('/jobs/test-1/input')) inputRequests.push(request.url())
  })
  await page.route('**/api/jobs', (route) => route.fulfill({
    json: [{ id: 'test-1', state: 'done', videoHash: 'a'.repeat(64) }],
  }))
  await page.route('**/jobs/test-1/bones.json', (route) => route.fulfill({ status: 404, body: '' }))
  await page.route('**/jobs/test-1/wall-bones.json', (route) => route.fulfill({ status: 404, body: '' }))
  await page.route('**/api/jobs/test-1/result', (route) => route.fulfill({
    json: { wall: { vertices: [[0, 0, 0], [1, 0, 0], [0, 1, 0]], triangles: [[0, 1, 2]] }, advice: [] },
  }))
  const bytes = await readFile(video)
  await page.route('**/jobs/test-1/preview.mp4', (route) => {
    const offset = Number(route.request().headers()['range']?.match(/^bytes=(\d+)-/)?.[1] ?? 0)
    return route.fulfill({
      status: 206,
      contentType: 'video/webm',
      headers: { 'accept-ranges': 'bytes', 'content-range': `bytes ${offset}-${bytes.length - 1}/${bytes.length}` },
      body: bytes.subarray(offset),
    })
  })
  await page.route('**/jobs/test-1/input.*', (route) => route.fulfill({ status: 404, body: '' }))
  await page.goto('./#/mac-result/test-1')
  const player = page.locator('video')
  await expect(player).toBeVisible()
  await expect.poll(() => player.evaluate((element) => element.currentSrc)).toContain('preview.mp4')
  await expect.poll(() => player.evaluate((element) => element.videoWidth)).toBeGreaterThan(0)
  expect(inputRequests).toEqual([])
})
