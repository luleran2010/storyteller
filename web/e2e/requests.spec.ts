import { expect, test } from '@playwright/test'
import { login } from './helpers'

test.beforeEach(async ({ request }) => {
  await request.post('/api/__mock/state', { data: { reset: true } })
})

async function openRun(page: import('@playwright/test').Page, module: string, params: Record<string, string>) {
  await page.getByRole('button', { name: 'Run calculation' }).click()
  const dialog = page.getByRole('dialog', { name: 'Run a calculation' })
  await dialog.getByRole('combobox', { name: 'Module', exact: true }).selectOption(module)
  for (const [k, v] of Object.entries(params)) await dialog.getByRole('combobox', { name: k, exact: true }).selectOption(v)
  return dialog
}

test('a missing required input blocks the run and can be requested from someone without a login', async ({ page }) => {
  await login(page, 'anna', '/calcs')
  const dialog = await openRun(page, 'fueleu_vessel', { vessel: 'V03' })
  const missing = dialog.locator('[data-testid="input-row"][data-status="missing"]')
  await expect(missing).toHaveCount(1)
  await expect(dialog.getByTestId('run-blocked')).toBeVisible()
  await expect(dialog.getByRole('button', { name: 'Run', exact: true })).toBeDisabled()

  await missing.getByTestId('request-btn').click()
  const req = page.getByRole('dialog', { name: 'Request a missing value' })
  await req.getByTestId('request-typed').fill('Aurora Cruises fleet operations')
  await req.getByTestId('request-save').click()
  await expect(req.getByTestId('request-message')).toContainText('fueleu_vessel')
  await req.getByRole('button', { name: 'Close' }).click()
  await expect(missing.getByTestId('open-request')).toContainText('Aurora Cruises fleet operations')

  await page.goto('/requests')
  await page.getByTestId('tab-asked-by').click()
  await expect(page.getByTestId('request-row')).toHaveCount(1)
  await expect(page.getByTestId('request-row')).toContainText('typed name')
})

test('a request to a person reaches their app user and closes when the value is entered', async ({ page }) => {
  await login(page, 'anna', '/calcs')
  const dialog = await openRun(page, 'cat11_use_phase', { product: 'W-46F', segment: 'container' })
  const optional = dialog.locator('[data-testid="input-row"][data-status="optional_missing"]')
  await expect(optional).toHaveCount(1)
  await expect(dialog.getByRole('button', { name: 'Run', exact: true })).toBeEnabled()
  await optional.getByTestId('request-btn').click()
  const req = page.getByRole('dialog', { name: 'Request a missing value' })
  await req.getByTestId('request-suggestion').filter({ hasText: 'Petri Salo' }).click()
  await expect(req.getByRole('status')).toContainText('Erik Engineer will see it')
  await req.getByTestId('request-save').click()
  await req.getByRole('button', { name: 'Close' }).click()
  await expect(optional.getByTestId('open-request')).toContainText('Petri Salo')
  await dialog.getByRole('button', { name: 'Cancel', exact: true }).click()

  await page.getByRole('button', { name: 'Sign out' }).click()
  await login(page, 'erik', '/requests')
  await expect(page.getByTestId('tab-asked-of')).toContainText('1')
  await expect(page.getByTestId('request-row')).toContainText('Petri Salo')

  await page.getByRole('button', { name: 'Sign out' }).click()
  await login(page, 'anna', '/requests')
  const r = await page.context().request.post('/api/facts/product.W-46F.methane_slip/override',
    { data: { value: '3.0', unit: 'g CH4/kWh', reason: 'Petri Salo, test bench note' } })
  expect(r.ok()).toBeTruthy()
  await page.getByTestId('tab-asked-by').click()
  await page.getByTestId('request-status').selectOption('answered')
  await expect(page.getByTestId('request-row')).toContainText('manual value by Anna Analyst')
  await expect(page.getByTestId('request-run')).toBeVisible()
})
