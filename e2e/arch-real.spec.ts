import { expect, test } from '@playwright/test'

// 実際の Mac の Arch 解析 API に動画を送る任意のテスト。環境変数がなければ飛ばす。
//   CRIMB_ARCH_URL    crimb-serve（CRIMB_JOBS_DIR / CRIMB_JOB_CMD 付き）の URL。例: http://127.0.0.1:18783/
//   CRIMB_ARCH_VIDEO  送る動画（ヘッドレス Chromium は H.264 を再生できないので WebM。test-fixtures/private/ に置く）
//   CRIMB_ARCH_HEIGHT 身長 cm（既定 168）
//   CRIMB_ARCH_EXPECT_ADVICE=1  登録済みの壁: Arch の助言が 1 件以上あることまで確かめる。
//                               未指定（未登録の壁）: 壁が返り、助言が 0 件でも端末内の改善ポイントが使えれば通す
// 動画は CRIMB_ARCH_URL（自分の Mac）にだけ送られる。tailnet の外の URL を指定しないこと
const base = process.env.CRIMB_ARCH_URL
const video = process.env.CRIMB_ARCH_VIDEO
const height = process.env.CRIMB_ARCH_HEIGHT ?? '168'
const expectAdvice = process.env.CRIMB_ARCH_EXPECT_ADVICE === '1'

test.skip(!base || !video, 'CRIMB_ARCH_URL と CRIMB_ARCH_VIDEO を指定したときだけ実行')
test.use({ baseURL: base })

test('@arch real Mac API returns a wall and timed advice', async ({ page }, info) => {
  test.setTimeout(40 * 60_000)
  const thirdParty: string[] = []
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.protocol.startsWith('http') && url.origin !== new URL(base!).origin && !request.isNavigationRequest()) thirdParty.push(url.hostname)
  })
  await page.goto('./#/new')
  await page.getByPlaceholder('例: 黄色テープ 3番').fill('Arch 実 API')
  await page.getByTestId('video-input').setInputFiles(video!)
  await page.getByRole('checkbox', { name: 'Mac にも送って壁の 3D と助言を作る' }).check({ timeout: 30_000 })
  await page.getByLabel('身長（cm）').fill(height)
  await page.getByRole('button', { name: '解析スタート' }).click()
  // 撮影条件の警告が出たらそのまま進める
  const proceed = page.getByRole('button', { name: 'このまま解析' })
  const result = page.getByRole('heading', { name: '改善ポイント' })
  await expect(proceed.or(result)).toBeVisible({ timeout: 20 * 60_000 })
  if (await proceed.isVisible()) await proceed.click()
  await expect(result).toBeVisible({ timeout: 20 * 60_000 })

  // 端末内の改善ポイントと混ざらないよう、Arch のセクションの中だけを見る
  const arch = page.getByTestId('arch-section')
  const wall = arch.getByRole('img', { name: /Mac で解析した壁の 3D 表示/ })
  await expect(wall.or(arch.getByRole('alert'))).toBeVisible({ timeout: 30 * 60_000 })
  await page.screenshot({ path: info.outputPath('arch-real.png'), fullPage: true })
  await expect(wall).toBeVisible()
  const jumps = arch.getByRole('button', { name: /秒の場面を見る/ })
  if (expectAdvice) {
    await expect(jumps.first()).toBeVisible()
    await jumps.first().click()
    await expect.poll(() => page.locator('video').evaluate((v) => (v as { currentTime: number }).currentTime)).toBeGreaterThan(0)
  } else if ((await jumps.count()) === 0) {
    await expect(arch.getByText('Mac からの助言はまだありません')).toBeVisible()
    await expect(page.getByRole('heading', { name: '改善ポイント' })).toBeVisible()
  }
  expect(thirdParty).toEqual([])
})
