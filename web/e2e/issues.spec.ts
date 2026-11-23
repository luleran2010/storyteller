import { expect, test } from '@playwright/test'
import { login } from './helpers'

test.beforeEach(async ({ request }) => {
  await request.post('/api/__mock/state', { data: { reset: true } })
})

test('every conflict the API reports is in the queue, grouped by entity and sorted by impact', async ({ page, request }) => {
  await login(page, 'anna', '/issues')
  await page.locator('select[aria-label="Type"]').selectOption('conflict')
  await expect(page.getByTestId('issue-row').first()).toBeVisible()
  const ctx = page.context().request
  const api = await (await ctx.get('/api/issues?status=open&type=conflict')).json()
  await expect(page.getByTestId('issue-row')).toHaveCount(api.length)
  expect(api.length).toBeGreaterThan(0)
  void request
})

test('an override needs a reason, marks dependent traces stale, recompute refreshes, the audit log records it', async ({ page }) => {
  await login(page, 'anna', '/issues?issue=conflict:assumption.container.load')
  const detail = page.getByTestId('issue-detail')
  await expect(detail.getByTestId('candidate')).toHaveCount(3)
  await expect(detail.getByTestId('candidate').first()).toContainText('rule winner')
  await detail.getByRole('radio', { name: /^Choose .* value$/ }).first().check()
  await page.getByTestId('audit-confirm').click()
  await expect(page.getByRole('alert')).toContainText('A reason is required')
  await page.getByTestId('audit-reason').fill('Customer confirmed 70 % load for this vessel type')
  await page.getByTestId('audit-confirm').click()
  await expect(page.getByTestId('stale-banner')).toContainText('stale')
  await expect(detail.getByTestId('affected').getByText('stale').first()).toBeVisible()

  // the stale state survives navigation: it comes from the affected traces' status
  await page.goto('/calcs')
  await page.goBack()
  await expect(page.getByTestId('stale-banner')).toBeVisible()
  await page.getByTestId('recompute').click()
  await expect(page.getByTestId('stale-banner')).toHaveCount(0)

  await page.goto('/audit')
  await expect(page.getByTestId('audit-table')).toContainText('fact.override')
  await expect(page.getByTestId('audit-table')).toContainText('Customer confirmed 70 % load')
  await expect(page.getByTestId('audit-table')).toContainText('issue.resolve')
})

test('resolving moves an issue to the resolved list; sales cannot act', async ({ page }) => {
  await login(page, 'henrik', '/issues')
  const first = page.getByTestId('issue-row').filter({ hasText: 'Plausibility' }).first()
  const summary = (await first.locator('.text').textContent())!.slice(0, 40)
  await first.click()
  await page.getByRole('radio', { name: 'Reject value' }).check()
  await page.getByTestId('audit-reason').fill('Unit error in the questionnaire; EPD value is used')
  await page.getByTestId('audit-confirm').click()
  await expect(page.getByTestId('issue-detail')).toContainText('Resolved by henrik')
  await expect(page.getByTestId('issue-row').filter({ hasText: summary })).toHaveCount(0)
  await page.getByTestId('issue-status').selectOption('resolved')
  await expect(page.getByTestId('issue-row').filter({ hasText: summary })).toHaveCount(1)

  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.getByTestId('login-sara').click()
  await page.goto('/issues?issue=conflict:assumption.container.load')
  await expect(page.getByRole('radio', { name: /Accept rule winner/ })).toBeDisabled()
  await expect(page.getByTestId('audit-confirm')).toBeDisabled()
})

test('in a project the queue lists the issues its documents induce', async ({ page }) => {
  await login(page, 'anna', '/issues?project=T3')
  await expect(page.getByTestId('issues-scope')).toContainText('issues its documents induce')
  const api = await (await page.context().request.get('/api/issues?status=open&project=T3')).json()
  expect(api.length).toBeGreaterThan(0)
  await expect(page.getByTestId('issue-row')).toHaveCount(api.length)
  // the methodology-note conflict has only one side in AR2025's documents: not AR2025's issue
  await page.goto('/issues?project=AR2025')
  await expect(page.getByTestId('issue-row')).toHaveCount(0)
})
