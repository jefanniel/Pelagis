import { expect, test } from '@playwright/test'

/*
 * The QR card a winning buyer prints: one page, on either paper size.
 *
 * The seed allocates one lot to dewi, but this test does not depend on it: the
 * list of won lots is answered with one real lot from the marketplace, so there
 * is always exactly one QR button. Needs the demo accounts and lots.
 */

/** Chrome writes the page tree uncompressed, so its page count can be read. */
function pageCount(pdf: Buffer): number {
  return Number(/\/Type\s*\/Pages[^>]*\/Count\s+(\d+)/.exec(pdf.toString('latin1'))?.[1])
}

test('the QR card prints on one page', async ({ page }) => {
  await page.route('**/api/v1/lots?won=1*', async (route) => {
    const response = await route.fetch({ url: route.request().url().replace(/\?.*/, '') })
    const [lot] = await response.json()
    await route.fulfill({ response, json: [{ ...lot, status: 'allocated', won_by_you: true }] })
  })
  await page.goto('/account')
  await page.getByLabel('Username').fill('dewi')
  await page.getByRole('textbox', { name: 'Kata sandi' }).fill('demo')
  await page.getByRole('button', { name: 'Masuk', exact: true }).last().click()
  await page.waitForURL((url) => url.pathname === '/marketplace')

  await page.goto('/account')
  await page.getByRole('button', { name: 'Buka QR Pelagis' }).click()
  await expect(page.getByTestId('qr-code-fish')).toBeVisible()
  for (const format of ['A4', 'Letter']) {
    for (const landscape of [false, true]) {
      expect(pageCount(await page.pdf({ format, landscape })), `${format}, landscape: ${landscape}`).toBe(1)
    }
  }
})
