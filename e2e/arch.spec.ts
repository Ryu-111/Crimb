import { expect, test, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

// Mac の Arch 解析 API（既存のジョブ API）を page.route で代わりに返す。実 API は arch-real.spec.ts
const video = fileURLToPath(new URL('./fixtures/no-person.webm', import.meta.url))
const videoBytes = readFileSync(video).length

const RESULT = {
  wall: {
    // 2×2 の格子を少し波打たせた壁
    vertices: [
      [0, 0, 0],
      [1, 0, 0.1],
      [2, 0, 0],
      [0, 1, 0.2],
      [1, 1, 0.4],
      [2, 1, 0.1],
      [0, 2, 0],
      [1, 2, 0.3],
      [2, 2, 0],
    ],
    triangles: [
      [0, 1, 4],
      [0, 4, 3],
      [1, 2, 5],
      [1, 5, 4],
      [3, 4, 7],
      [3, 7, 6],
      [4, 5, 8],
      [4, 8, 7],
    ],
  },
  advice: [
    { title: '左足をもっと高く', observation: '1.5 秒で左足が届く範囲に余裕があります', startSec: 1.5 },
    { title: '腰を壁に寄せる', observation: '2.4 秒で腰が壁から離れています', startSec: 2.4 },
  ],
}

interface Seen {
  headers?: Record<string, string>
  bytes?: number
  polls: number
}

async function mockApi(page: Page, opts: { failPost?: boolean; result?: unknown; done?: () => boolean } = {}): Promise<Seen> {
  const seen: Seen = { polls: 0 }
  await page.route('**/api/jobs', async (route) => {
    const req = route.request()
    if (req.method() === 'GET') return route.fulfill({ json: [] })
    seen.headers = req.headers()
    seen.bytes = req.postDataBuffer()?.length
    if (opts.failPost) return route.fulfill({ status: 500, body: 'boom' })
    return route.fulfill({ json: { id: 'e2e-1' } })
  })
  await page.route('**/api/jobs/e2e-1', (route) => {
    seen.polls++
    const done = opts.done ? opts.done() : seen.polls >= 2
    return route.fulfill({ json: done ? { state: 'done', stage: 'view' } : { state: 'running', stage: 'wall' } })
  })
  await page.route('**/api/jobs/e2e-1/result', (route) => route.fulfill({ json: opts.result ?? RESULT }))
  return seen
}

function watchThirdParty(page: Page): string[] {
  const thirdParty: string[] = []
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.protocol.startsWith('http') && url.origin !== new URL(page.url()).origin && !request.isNavigationRequest()) {
      thirdParty.push(url.hostname)
    }
  })
  return thirdParty
}

async function startWithMac(page: Page, name: string) {
  await page.goto('./#/new')
  await page.getByPlaceholder('例: 黄色テープ 3番').fill(name)
  await page.getByTestId('video-input').setInputFiles(video)
  const mac = page.getByRole('checkbox', { name: 'Mac にも送って壁の 3D と助言を作る' })
  await mac.check()
  await expect(page.getByText(/Mac（このページの配信元/).first()).toBeVisible()
  const start = page.getByRole('button', { name: '解析スタート' })
  await page.getByLabel('身長（cm）').fill('20')
  await expect(start).toBeDisabled()
  await page.getByLabel('身長（cm）').fill('168')
  await start.click()
  await page.getByRole('button', { name: 'このまま解析' }).click({ timeout: 120_000 })
  await expect(page.getByText('撮影条件を見直しましょう')).toBeVisible({ timeout: 180_000 })
}

test('without the Mac API only the on-device flow is offered', async ({ page }) => {
  const health = page.waitForResponse((r) => r.url().endsWith('/api/jobs'))
  await page.goto('./#/new')
  await health
  await expect(page.getByText('動画は端末の中だけで解析され、外部には送信されません')).toBeVisible()
  await expect(page.getByRole('checkbox', { name: /Mac にも送って/ })).toHaveCount(0)
})

test('Mac analysis: wall 3D, advice seeks the video, saved and shown again', async ({ page }, info) => {
  const thirdParty = watchThirdParty(page)
  const seen = await mockApi(page)
  await startWithMac(page, 'Arch 課題')

  // Mac の結果: 壁の 3D と時刻付きの助言
  await expect(page.getByRole('heading', { name: 'Mac で壁の 3D と助言（Arch）' })).toBeVisible()
  await expect(page.getByRole('img', { name: /Mac で解析した壁の 3D 表示（三角形 8 枚）/ })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText('入力した身長 168 cm')).toBeVisible()
  expect(seen.headers?.['x-crimb']).toBe('1')
  expect(seen.headers?.['x-crimb-height-cm']).toBe('168')
  expect(seen.headers?.['content-type']).toBe('video/webm')
  expect(seen.bytes).toBe(videoBytes)

  const arch = page.getByTestId('arch-section')
  await expect(arch.getByRole('link', { name: '動画・3D・助言の結果を開く' })).toHaveAttribute('href', '#/mac-result/e2e-1')
  await arch.getByRole('button', { name: '▶ 1.5秒の場面を見る' }).click()
  await expect.poll(() => page.locator('video').evaluate((v) => (v as { currentTime: number }).currentTime)).toBeCloseTo(1.5, 1)
  await page.screenshot({ path: info.outputPath('arch-result.png'), fullPage: true })

  await page.getByRole('button', { name: '記録を保存' }).click()
  await expect(page).toHaveURL(/#\/session\/\d+/)
  await page.reload()
  await expect(page.getByRole('img', { name: /Mac で解析した壁の 3D 表示/ })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText('腰を壁に寄せる')).toBeVisible()
  await expect(page.getByText('入力した身長 168 cm')).toBeVisible()
  expect(thirdParty).toEqual([])
})

test('Mac analysis failure keeps the on-device result usable', async ({ page }) => {
  const thirdParty = watchThirdParty(page)
  await mockApi(page, { failPost: true })
  await startWithMac(page, 'Arch 失敗')
  await expect(page.getByRole('alert').filter({ hasText: '端末内の解析結果はそのまま使えます' })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText('撮影条件を見直しましょう')).toBeVisible()
  await expect(page.getByRole('button', { name: '動画を Mac に送って解析し直す' })).toBeVisible()
  await page.getByRole('button', { name: '記録を保存' }).click()
  await expect(page).toHaveURL(/#\/session\/\d+/)
  expect(thirdParty).toEqual([])
})

test('unregistered wall: wall only, no Mac advice, on-device advice still shown', async ({ page }) => {
  await mockApi(page, { result: { wall: RESULT.wall, advice: [] } })
  await startWithMac(page, 'Arch 未登録壁')
  const arch = page.getByTestId('arch-section')
  await expect(arch.getByRole('img', { name: /Mac で解析した壁の 3D 表示/ })).toBeVisible({ timeout: 30_000 })
  await expect(arch.getByText('Mac からの助言はまだありません')).toBeVisible()
  await expect(arch.getByRole('button', { name: /秒の場面を見る/ })).toHaveCount(0)
  await expect(page.getByText('撮影条件を見直しましょう')).toBeVisible()
})

test('saving before the Mac finishes writes its result into the saved record', async ({ page }) => {
  let release = false
  await mockApi(page, { done: () => release })
  await startWithMac(page, 'Arch 途中保存')
  const arch = page.getByTestId('arch-section')
  await expect(arch.getByText(/Mac で解析中（解析中・wall）/)).toBeVisible({ timeout: 30_000 })
  await page.getByRole('button', { name: '記録を保存' }).click()
  await expect(page).toHaveURL(/#\/session\/\d+/)
  await expect(arch.getByText(/Mac で解析中/)).toBeVisible()
  release = true
  await expect(arch.getByRole('img', { name: /Mac で解析した壁の 3D 表示/ })).toBeVisible({ timeout: 30_000 })
  // 書き込まれたので、読み込み直しても残る
  await page.reload()
  await expect(page.getByTestId('arch-section').getByText('腰を壁に寄せる')).toBeVisible({ timeout: 30_000 })
  await page.getByRole('link', { name: '動画・3D・助言の結果を開く' }).click()
  await expect(page).toHaveURL(/#\/mac-result\/e2e-1$/)
  await expect(page.getByRole('heading', { name: '壁の3Dとアドバイス' })).toBeVisible()
})
