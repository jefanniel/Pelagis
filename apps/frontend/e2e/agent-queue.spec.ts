import { expect, test, type Page } from '@playwright/test'

/*
 * The approval queue, end to end, with no model: the proposals come from
 *   python -m scripts.seed_agent_demo --reset --with-queue
 * (three pending proposals made through the agent's own propose_bid). Run that
 * before each run of this file; the test approves, skips and races them.
 *
 * The API must run with PELAGIS_AGENT_DEMO_MODE=1 for the bot step.
 */

const MANDATE = '/agent/mandate_demo_agent_queue'

test.describe.serial('approval queue', () => {
  let page: Page
  const consoleErrors: string[] = []

  test.beforeAll(async ({ browser }) => {
    page = await browser.newPage()
    page.on('console', (m) => {
      if (m.type() === 'error') consoleErrors.push(m.text())
    })
    await page.goto(`/account?next=${MANDATE}`)
    await page.getByLabel('Username').fill('dewi')
    await page.getByRole('textbox', { name: 'Kata sandi' }).fill('demo')
    await page.getByRole('button', { name: 'Masuk', exact: true }).last().click()
    // The login URL carries the path in ?next=, so match the pathname, not a glob.
    await page.waitForURL((url) => url.pathname === MANDATE)
  })

  test.afterAll(async () => {
    expect(consoleErrors).toEqual([])
    await page.close()
  })

  test('shows every pending proposal with its total, market price and countdown', async () => {
    // The phone menu, and its badge, are on the main pages only.
    await page.goto('/marketplace')
    await expect(page.locator('nav[aria-label="Menu utama, ponsel"]').getByText('3 usulan menunggu persetujuan')).toBeAttached()
    await page.goto('/agent/approvals')
    const approve = page.getByRole('button', { name: /^Setujui bid Rp/ })
    await expect(approve).toHaveCount(3)
    await expect(page.getByRole('button', { name: 'Setujui bid Rp1.340.000' })).toBeVisible() // 20 kg x Rp67.000
    await expect(page.getByText(/Harga pasaran sekitar Rp[\d.]+\/kg \(median \d+ lelang Pelagis/).first()).toBeVisible()
    await expect(page.getByText(/lelang selesai .* lagi/).first()).toBeVisible()
    await expect(page.getByRole('button', { name: /^Setujui semua \(3\)/ })).toBeVisible()
  })

  test('approving places the bid', async () => {
    const card = page.locator('article', { has: page.getByRole('button', { name: 'Setujui bid Rp1.340.000' }) })
    await card.getByRole('button', { name: 'Setujui bid Rp1.340.000' }).click()
    await expect(page.getByText('Bid Rp1.340.000 terpasang.')).toBeVisible()
  })

  test('skipping is recorded', async () => {
    const card = page.locator('article', { has: page.getByRole('button', { name: 'Setujui bid Rp1.980.000' }) })
    await card.getByRole('button', { name: 'Lewati' }).click()
    await expect(page.getByText('Dilewati').first()).toBeVisible()
  })

  test('a proposal beaten by another bid fails its recheck with a readable reason', async () => {
    await page.goto(MANDATE)
    await page.getByRole('button', { name: 'Bot mendahului usulan ini' }).first().click()
    await expect(page.getByText(/Bot memasang Rp68\.000\/kg/)).toBeVisible()
    await page.getByRole('button', { name: 'Setujui bid Rp1.675.000' }).click()
    await expect(page.getByText('Tidak jadi dipasang: Keduluan bid lain Rp68.000/kg.')).toBeVisible()
  })

  test('the queue is empty afterwards and the badge is gone', async () => {
    await page.goto('/agent/approvals')
    await expect(page.getByRole('button', { name: /^Setujui bid Rp/ })).toHaveCount(0)
    const counted = page.waitForResponse((r) => r.url().includes('/bid-proposals?status=pending'))
    await page.goto('/marketplace')
    await counted
    await expect(page.locator('nav[aria-label="Menu utama, ponsel"]').getByText(/usulan menunggu persetujuan/)).toHaveCount(0)
  })
})
