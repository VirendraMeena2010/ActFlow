import { expect, test, type Page } from '@playwright/test'

const viewports = [
  { name: 'desktop', width: 1440, height: 960 },
  { name: 'laptop', width: 1280, height: 800 },
  { name: 'small-laptop', width: 1024, height: 768 },
  { name: 'tablet', width: 768, height: 1024 },
  { name: 'mobile', width: 390, height: 844 },
  { name: 'small-mobile', width: 320, height: 740 },
]

// All API traffic is fulfilled locally in the browser. No backend or real identities are used.
async function mockAuthentication(page: Page, environment: 'fresh' | 'admin' | 'unassigned' = 'fresh') {
  const controls = {
    credentialStatus: 200,
    restorationFails: false,
    pauseAuthentication: null as Promise<void> | null,
    requests: [] as Array<{ path: string; method: string; body: unknown }>,
    unhandled: [] as string[],
  }
  await page.route('**/api/**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname.replace(/^\/api\/v1/, '')
    const headers = { 'access-control-allow-origin': '*', 'access-control-allow-headers': 'Authorization, Content-Type', 'access-control-allow-methods': 'GET, POST, OPTIONS' }
    if (request.method() === 'OPTIONS') { await route.fulfill({ status: 200, headers }); return }
    controls.requests.push({ path, method: request.method(), body: request.postData() ? request.postDataJSON() : undefined })
    if (request.method() === 'POST' && ['/auth/login', '/auth/register'].includes(path)) {
      await controls.pauseAuthentication
      const body = controls.credentialStatus >= 400 ? { detail: path === '/auth/login' ? 'Invalid credentials.' : 'Registration could not be completed.' } : { access_token: 'synthetic-auth-token' }
      await route.fulfill({ status: controls.credentialStatus, headers, contentType: 'application/json', body: JSON.stringify(body) })
      return
    }
    expect(request.headers().authorization).toBe('Bearer synthetic-auth-token')
    if (path === '/auth/me') {
      await route.fulfill({ status: controls.restorationFails ? 503 : 200, headers, contentType: 'application/json', body: JSON.stringify(controls.restorationFails ? { detail: 'Session service is temporarily unavailable.' } : { id: 'auth-user', email: 'alex@example.test', display_name: 'Alex Morgan' }) })
      return
    }
    if (path === '/auth/logout' && request.method() === 'POST') { await route.fulfill({ status: 204, headers }); return }
    let body: unknown
    if (path === '/organizations') body = environment === 'fresh' ? [] : [{ id: 'auth-org', name: 'Example organization', slug: 'example', status: 'active', timezone: 'UTC' }]
    else if (path === '/organizations/auth-org/access') body = { organization_id: 'auth-org', role: environment === 'admin' ? 'admin' : 'member', environment: environment === 'admin' ? 'admin' : 'employee', workspace_id: null, can_create_workspaces: environment === 'admin' }
    else if (/^\/organizations\/auth-org\/(workspaces|members|invitations)$/.test(path)) body = []
    else {
      controls.unhandled.push(`${request.method()} ${path}`)
      await route.fulfill({ status: 404, headers, contentType: 'application/json', body: JSON.stringify({ detail: 'Unhandled controlled test route.' }) })
      return
    }
    await route.fulfill({ headers, contentType: 'application/json', body: JSON.stringify(body) })
  })
  return controls
}

async function fillCredentials(page: Page, kind: 'login' | 'register') {
  await page.getByLabel('Email', { exact: true }).fill('alex@example.test')
  if (kind === 'register') await page.getByLabel('Display name', { exact: true }).fill(' Alex Morgan ')
  await page.getByLabel('Password', { exact: true }).fill('twelve-chars-long')
}

for (const viewport of viewports) {
  for (const kind of ['login', 'register'] as const) {
    test(`${kind} visual layout, visibility and public navigation (${viewport.name})`, async ({ page }, testInfo) => {
      await page.setViewportSize(viewport)
      const errors: string[] = []
      const requests: string[] = []
      page.on('pageerror', (error) => errors.push(String(error)))
      page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()) })
      await page.route('**/api/**', async (route) => { requests.push(route.request().url()); await route.abort() })
      await page.goto(`/${kind}`)
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(kind === 'login' ? 'Welcome back' : 'Create your account')
      await expect(page.locator('.app-shell')).toHaveCount(0)
      await expect(page.locator('.af-auth-header')).toBeVisible()
      await expect(page.getByRole('checkbox')).toHaveCount(0)
      await expect(page.getByRole('link', { name: /forgot|reset password/i })).toHaveCount(0)
      await expect(page.locator('form input')).toHaveCount(kind === 'login' ? 2 : 3)
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
      if (viewport.width <= 600) {
        for (const control of await page.locator('.af-auth-header a, .af-auth-form input, .af-auth-form button, .af-auth-switch a').all()) {
          const bounds = await control.boundingBox()
          expect(bounds?.height).toBeGreaterThanOrEqual(44)
          expect(bounds?.width).toBeGreaterThanOrEqual(44)
        }
        expect(await page.getByLabel('Password', { exact: true }).evaluate((element) => Number.parseFloat(getComputedStyle(element).fontSize))).toBeGreaterThanOrEqual(16)
      }
      await page.screenshot({ path: testInfo.outputPath(`${kind}-top.png`) })
      await page.screenshot({ path: testInfo.outputPath(`${kind}-full.png`), fullPage: true })

      await page.keyboard.press('Tab')
      await expect(page.getByRole('link', { name: 'Skip to main content' })).toBeFocused()
      await page.keyboard.press('Enter')
      await expect(page.locator('#auth-main')).toBeFocused()
      await page.getByLabel('Password', { exact: true }).fill('twelve-chars-long')
      await page.getByRole('button', { name: 'Show password' }).focus()
      await page.keyboard.press('Space')
      await expect(page.getByLabel('Password', { exact: true })).toHaveAttribute('type', 'text')
      await expect(page.getByLabel('Password', { exact: true })).toHaveValue('twelve-chars-long')
      await page.getByRole('button', { name: 'Hide password' }).click()
      await expect(page.getByLabel('Password', { exact: true })).toHaveAttribute('type', 'password')

      await page.getByRole('link', { name: kind === 'login' ? 'Sign Up' : 'Sign In', exact: true }).click()
      await expect(page).toHaveURL(kind === 'login' ? /\/register$/ : /\/login$/)
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(kind === 'login' ? 'Create your account' : 'Welcome back')
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
      await page.getByRole('link', { name: 'Back to ActFlow', exact: true }).click()
      await expect(page.getByRole('heading', { level: 1 })).toContainText('Your business moves.')
      expect(requests).toEqual([])
      expect(errors).toEqual([])
    })
  }
}

test('sign-in errors preserve credentials and a successful retry uses the backend Admin destination', async ({ page }) => {
  const controls = await mockAuthentication(page, 'admin')
  controls.credentialStatus = 401
  await page.goto('/login')
  await fillCredentials(page, 'login')
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('Invalid credentials.')
  await expect(page.getByLabel('Email', { exact: true })).toHaveValue('alex@example.test')
  await expect(page.getByLabel('Password', { exact: true })).toHaveValue('twelve-chars-long')
  await expect(page.getByRole('button', { name: 'Sign In', exact: true })).toBeEnabled()
  controls.credentialStatus = 200
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
  await expect(page).toHaveURL(/\/admin$/)
  await expect(page.getByRole('heading', { name: 'Organization overview', exact: true })).toBeVisible()
  await expect(page.locator('.app-header')).toBeVisible()
  await expect(page.locator('.af-auth-page')).toHaveCount(0)
  const login = controls.requests.filter((request) => request.path === '/auth/login')
  expect(login).toHaveLength(2)
  expect(login[1].body).toEqual({ email: 'alex@example.test', password: 'twelve-chars-long' })
  expect(controls.requests.some((request) => /\/daily-workspaces|\/conversations|\/memories/.test(request.path))).toBe(false)
  expect(controls.unhandled).toEqual([])
})

test('registration handles server errors, disables submission, and creates only an account before onboarding', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const controls = await mockAuthentication(page)
  controls.credentialStatus = 409
  await page.goto('/register')
  await fillCredentials(page, 'register')
  await page.getByRole('button', { name: 'Create Account', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('Registration could not be completed.')
  await expect(page.getByLabel('Display name', { exact: true })).toHaveValue(' Alex Morgan ')
  controls.credentialStatus = 201
  let release!: () => void
  controls.pauseAuthentication = new Promise<void>((resolve) => { release = resolve })
  await page.getByRole('button', { name: 'Create Account', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Creating account...' })).toBeDisabled()
  await expect(page.getByRole('form', { name: 'Register account' })).toHaveAttribute('aria-busy', 'true')
  for (const name of ['Email', 'Display name', 'Password']) await expect(page.getByLabel(name, { exact: true })).toBeDisabled()
  await expect(page.getByRole('button', { name: 'Show password' })).toBeDisabled()
  await page.getByRole('form', { name: 'Register account' }).evaluate((form) => form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })))
  expect(controls.requests.filter((request) => request.path === '/auth/register')).toHaveLength(2)
  release()
  await expect(page).toHaveURL(/\/onboarding$/)
  await expect(page.getByRole('heading', { name: 'Join or establish an organization', exact: true })).toBeVisible()
  expect(controls.requests.filter((request) => request.path === '/auth/register')[1].body).toEqual({ email: 'alex@example.test', password: 'twelve-chars-long', display_name: 'Alex Morgan' })
  expect(controls.requests.filter((request) => request.method === 'POST' && request.path !== '/auth/register')).toEqual([])
  expect(controls.unhandled).toEqual([])
})

test('a registered Employee remains unassigned after sign-in instead of gaining workspace access', async ({ page }) => {
  const controls = await mockAuthentication(page, 'unassigned')
  await page.goto('/login')
  await fillCredentials(page, 'login')
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
  await expect(page).toHaveURL(/\/employee$/)
  await expect(page.getByRole('heading', { name: 'Awaiting workspace assignment', exact: true })).toBeVisible()
  expect(controls.requests.filter((request) => request.method === 'POST' && request.path !== '/auth/login')).toEqual([])
  expect(controls.unhandled).toEqual([])
})

test('an anonymous invitation survives the sign-in to sign-up handoff without automatic acceptance', async ({ page }) => {
  const controls = await mockAuthentication(page)
  await page.goto('/invitations/accept?token=synthetic-invitation-token')
  await expect(page).toHaveURL(/\/login$/)
  await page.getByRole('link', { name: 'Sign Up', exact: true }).click()
  await fillCredentials(page, 'register')
  await page.getByRole('button', { name: 'Create Account', exact: true }).click()
  await expect(page).toHaveURL(/\/invitations\/accept\?token=synthetic-invitation-token$/)
  await expect(page.getByLabel('Invitation token', { exact: true })).toHaveValue('synthetic-invitation-token')
  expect(controls.requests.filter((request) => request.method === 'POST' && request.path !== '/auth/register')).toEqual([])
  expect(controls.unhandled).toEqual([])
})

for (const kind of ['login', 'register'] as const) {
  test(`${kind} partial success retries restoration without submitting credentials again`, async ({ page }) => {
    const controls = await mockAuthentication(page)
    controls.restorationFails = true
    await page.goto(`/${kind}`)
    await fillCredentials(page, kind)
    await page.getByRole('button', { name: kind === 'login' ? 'Sign In' : 'Create Account', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('Sign-in succeeded but session restoration failed.')
    await expect(page.getByRole('button', { name: 'Retry session restoration' })).toBeEnabled()
    await expect(page.getByRole('button', { name: 'Sign out locally' })).toBeEnabled()
    controls.restorationFails = false
    await page.getByRole('button', { name: 'Retry session restoration' }).click()
    await expect(page).toHaveURL(/\/onboarding$/)
    expect(controls.requests.filter((request) => request.path === `/auth/${kind}`)).toHaveLength(1)
    expect(controls.requests.filter((request) => request.path === '/auth/me')).toHaveLength(2)
    expect(controls.unhandled).toEqual([])
  })
}

test('transient stored-session failure retains the existing local sign-out recovery', async ({ page }) => {
  const controls = await mockAuthentication(page)
  controls.restorationFails = true
  await page.addInitScript(() => localStorage.setItem('actflow_token', 'synthetic-auth-token'))
  await page.goto('/login')
  await expect(page.getByRole('alert')).toContainText('Unable to restore your session.')
  await page.getByRole('button', { name: 'Sign out locally' }).click()
  await expect(page.getByRole('button', { name: 'Sign In', exact: true })).toBeEnabled()
  await expect(page.getByRole('button', { name: 'Retry session restoration' })).toHaveCount(0)
  expect(await page.evaluate(() => localStorage.getItem('actflow_token'))).toBeNull()
  expect(controls.requests.filter((request) => request.path === '/auth/logout')).toHaveLength(1)
  expect(controls.requests.some((request) => ['/auth/login', '/auth/register'].includes(request.path))).toBe(false)
  expect(controls.unhandled).toEqual([])
})
