import { expect, test } from '@playwright/test'

const viewports = [
  { name: 'desktop', width: 1440, height: 960 },
  { name: 'laptop', width: 1280, height: 800 },
  { name: 'small-laptop', width: 1024, height: 768 },
  { name: 'tablet', width: 768, height: 1024 },
  { name: 'mobile', width: 390, height: 844 },
  { name: 'small-mobile', width: 320, height: 740 },
]

for (const viewport of viewports) {
  test(`public landing, navigation and illustrative previews (${viewport.name})`, async ({ page }, testInfo) => {
    await page.setViewportSize(viewport)
    const errors: string[] = []
    const unexpectedRequests: string[] = []
    page.on('pageerror', (error) => errors.push(String(error)))
    page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()) })
    await page.route('**/api/**', async (route) => {
      unexpectedRequests.push(route.request().url())
      await route.abort()
    })
    page.on('request', (request) => {
      if (/youtube|youtu\.be/.test(new URL(request.url()).hostname)) unexpectedRequests.push(request.url())
    })

    await page.goto('/')
    await expect(page.getByRole('heading', { level: 1 })).toContainText('Your business moves.')
    await expect(page.getByText('Product demo coming soon')).toBeAttached()
    await expect(page.locator('.app-shell')).toHaveCount(0)
    await expect(page.locator('iframe')).toHaveCount(0)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    if (viewport.width <= 600) {
      for (const control of await page.locator('.lp-hero-actions a, .lp-menu-toggle, .lp-preview-switch button, .lp-preview-proposal a').all()) {
        const bounds = await control.boundingBox()
        expect(bounds?.width).toBeGreaterThanOrEqual(44)
        expect(bounds?.height).toBeGreaterThanOrEqual(44)
      }
    }
    await page.screenshot({ path: testInfo.outputPath('landing-top.png') })
    await page.screenshot({ path: testInfo.outputPath('landing-full.png'), fullPage: true })

    await page.getByRole('button', { name: 'General Assistant', exact: true }).click()
    await expect(page.getByText('How should we approach our next launch?')).toBeVisible()
    await expect(page.getByRole('button', { name: 'General Assistant', exact: true })).toHaveAttribute('aria-pressed', 'true')
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    await page.getByRole('button', { name: 'Daily Workspace', exact: true }).click()
    await expect(page.getByText('What needs my attention today?')).toBeVisible()

    const navigation = page.getByRole('navigation', { name: 'Landing navigation' })
    if (viewport.width <= 800) {
      await page.getByRole('button', { name: 'Open navigation' }).click()
      await expect(navigation).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(navigation).toBeHidden()
      await expect(page.getByRole('button', { name: 'Open navigation' })).toBeFocused()
    }

    for (const target of [
      { name: 'Product', id: 'product' },
      { name: 'Features', id: 'features' },
      { name: 'How it works', id: 'how-it-works' },
      { name: 'View Demo', id: 'demo' },
    ]) {
      if (viewport.width <= 800) await page.getByRole('button', { name: 'Open navigation' }).click()
      await navigation.getByRole('link', { name: target.name, exact: true }).click()
      await expect(page).toHaveURL(new RegExp(`#${target.id}$`))
      if (viewport.width <= 800) await expect(navigation).toBeHidden()
      const bounds = await page.locator(`#${target.id}`).boundingBox()
      expect(bounds?.y).toBeGreaterThanOrEqual(70)
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    }

    await page.getByText('Privacy Policy', { exact: true }).click()
    await expect(page.getByText(/The Privacy Policy is not yet published/)).toBeVisible()
    await page.getByText('Terms of Service', { exact: true }).click()
    await expect(page.getByText(/The Terms of Service are not yet published/)).toBeVisible()

    await page.getByRole('link', { name: 'Sign Up', exact: true }).click()
    await expect(page).toHaveURL(/\/register$/)
    await expect(page.getByRole('form', { name: 'Register account' })).toBeVisible()
    await expect(page.getByText(/Workspace access is set during organization onboarding, not account creation/)).toBeVisible()
    await expect(page.locator('.af-auth-header')).toBeVisible()
    await expect(page.locator('.app-header')).toHaveCount(0)
    await page.goto('/')
    if (viewport.width <= 800) await page.getByRole('button', { name: 'Open navigation' }).click()
    await navigation.getByRole('link', { name: 'Sign In', exact: true }).click()
    await expect(page).toHaveURL(/\/login$/)
    await expect(page.getByRole('form', { name: 'Sign in' })).toBeVisible()
    expect(unexpectedRequests).toEqual([])
    expect(errors).toEqual([])
  })
}

test('keyboard skip link reaches the public content and the primary CTA uses existing registration', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 })
  await page.goto('/')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to main content' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#landing-main')).toBeFocused()
  await page.locator('.lp-hero-actions').getByRole('link', { name: 'Get Started', exact: true }).click()
  await expect(page).toHaveURL(/\/register$/)
  await expect(page.getByRole('heading', { name: 'Create your account', exact: true })).toBeVisible()
})
