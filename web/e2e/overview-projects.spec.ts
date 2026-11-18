import { expect, test } from '@playwright/test'
import { login } from './helpers'

test.beforeEach(async ({ request }) => {
  await request.post('/api/__mock/state', { data: { reset: true } })
})

test('the overview lists the projects for all projects and is the project page with its data health in a project; health counts link to filtered lists', async ({ page }) => {
  await login(page, 'henrik', '/?scope=all')
  const cards = page.getByTestId('project-card')
  await expect(cards.first()).toBeVisible()
  const n = await cards.count()
  await expect(page.getByTestId('headline-card')).toHaveCount(0)
  const projectsLink = page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Projects' })
  await expect(projectsLink).toHaveCount(0)
  // the project list's filters and New project (disabled: no write path) are on the overview
  await expect(page.getByRole('button', { name: 'New project' })).toBeDisabled()
  await page.locator('select[aria-label="Kind"]').selectOption('tender')
  await expect(cards.first()).toBeVisible()
  for (const text of await cards.allTextContents()) expect(text.toLowerCase()).toContain('tender')
  await page.locator('select[aria-label="Kind"]').selectOption('')
  await page.locator('select[aria-label="Status"]').selectOption('')
  expect(await cards.count()).toBeGreaterThanOrEqual(n)
  await page.locator('select[aria-label="Status"]').selectOption('active')
  await expect(cards).toHaveCount(n)
  // the old project list address lands on the all-projects overview
  await page.goto('/projects')
  await expect(page).toHaveURL(/\/$|\/\?/)
  await expect(cards).toHaveCount(n)
  await page.getByTestId('project-switcher').click()
  await page.getByRole('option', { name: /Customer FuelEU story/ }).first().click()
  await expect(page.getByTestId('project-switcher')).toContainText('Customer FuelEU story')
  // in a project the overview is the project page: its tabs and the project's data health, no project cards
  await expect(page.locator('main h1')).toContainText('Customer FuelEU story')
  await expect(page.getByRole('tab', { name: 'Members' })).toBeVisible()
  await expect(page.getByTestId('data-health')).toBeVisible()
  await expect(cards).toHaveCount(0)
  await page.getByTestId('project-switcher').click()
  await page.getByRole('option', { name: 'All projects' }).click()
  await expect(cards).toHaveCount(n)
  await expect(projectsLink).toHaveCount(0)
  // a card opens that project's overview
  await cards.filter({ hasText: 'FUELEU' }).click()
  await expect(page).toHaveURL(/project=FUELEU/)
  await expect(page.getByRole('tab', { name: 'Members' })).toBeVisible()
  // the Overview crumb leads to the project's overview (its Summary); the project stays selected
  await page.getByRole('tab', { name: 'Members' }).click()
  await expect(page).toHaveURL(/tab=members/)
  await page.getByRole('navigation', { name: 'Breadcrumb' }).getByRole('link', { name: 'Overview' }).click()
  await expect(page).not.toHaveURL(/tab=members/)
  await expect(page).toHaveURL(/project=FUELEU/)
  await expect(page.getByTestId('data-health')).toBeVisible()
  await page.getByTestId('project-switcher').click()
  await page.getByRole('option', { name: 'All projects' }).click()
  await page.getByTestId('health-conflict').click()
  await expect(page).toHaveURL(/\/issues\?type=conflict/)
  await expect(page.locator('select[aria-label="Type"]')).toHaveValue('conflict')
})

test('a project assumption marks project traces stale and is counted on the project card', async ({ page }) => {
  await login(page, 'anna', '/projects/FUELEU?project=FUELEU')
  // the project page has no Assumptions tab: a project assumption comes from a data issue in the project (same call)
  await expect(page.getByRole('tab', { name: 'Assumptions' })).toHaveCount(0)
  const r = await page.request.post('/api/facts/assumption.container.hours/override',
    { data: { value: '7200', reason: 'Customer duty cycle from the tender Q&A', project: 'FUELEU' } })
  expect(r.ok()).toBeTruthy()
  await page.goto('/projects/FUELEU?project=FUELEU&tab=assumptions')       // an old link opens the summary
  await expect(page.getByRole('tab', { name: 'Summary' })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId('project-stale')).toContainText('Company-level calculations are not affected')
  // the banner says which input changed, from what to what
  await expect(page.getByTestId('project-stale')).toContainText('since an input changed: assumption.container.hours')
  await page.getByTestId('toggle-stale-changes').click()
  const change = page.getByTestId('changed-input').first()
  await expect(change).toContainText('assumption.container.hours')
  await expect(change).toContainText('7,200')
  await expect(change).toContainText('project FUELEU')
  // recomputing replaces the stale traces: the banner and the count clear without a reload
  await page.getByTestId('project-stale').getByRole('button', { name: 'Recompute now' }).click()
  await expect(page.getByTestId('project-stale')).toHaveCount(0)

  await page.goto('/?scope=all')
  const card = page.getByTestId('project-card').filter({ hasText: 'FUELEU' })
  await expect(card.getByTestId('card-assumptions')).toHaveText(/^[1-9]\d*$/)

  await page.goto('/audit')
  await expect(page.getByTestId('audit-table')).toContainText('project_assumption.set')
})

test('removing a member is stored as an exclusion and stays removed; adding needs a reason', async ({ page }) => {
  await login(page, 'sara', '/projects/T1?project=T1&tab=members')
  const docs = page.getByTestId('members-document')
  await expect(docs.locator('tbody tr').first()).toBeVisible()
  const first = docs.locator('tbody tr').first()
  const docId = (await first.locator('td.obj').textContent())!.trim()
  await first.getByRole('button', { name: 'Remove' }).click()
  await page.getByTestId('audit-reason').fill('Belongs to another tender')
  await page.getByTestId('audit-confirm').click()
  await expect(docs.locator('tr', { hasText: docId })).toContainText('excluded')
  await page.goto('/documents?project=T1')
  await expect(page.getByTestId('doc-table')).not.toContainText(docId)
})

test('claims: a phrase check finds the rejected claim and where it is used; settings show roles and modules', async ({ page }) => {
  await login(page, 'sara', '/claims')
  await page.getByTestId('claim-search').fill('zero-emission ready')
  const row = page.getByTestId('claim-table').locator('tbody tr').first()
  await expect(row).toContainText('C02')
  await expect(row).toContainText('rejected')
  await expect(row).toContainText('issue')
  await page.goto('/settings')
  await expect(page.getByText('Approve narratives, decide claims')).toBeVisible()
  await expect(page.getByText('cat11_use_phase').first()).toBeVisible()
})

test('a fact in the project members opens its evidence in the project scope', async ({ page }) => {
  await login(page, 'anna', '/?project=T1&tab=members')
  const fact = page.getByTestId('member-fact').first()
  const key = (await fact.textContent())!.trim()
  await fact.click()
  await expect(page).toHaveURL(new RegExp(`ev=.*fact.*T1(/|%2F)${key.replace(/\./g, '\.')}`))
  await expect(page.getByTestId('evidence-panel')).toContainText('project members')
})

test('calculation members say where each trace was computed; the project own runs come first', async ({ page }) => {
  await login(page, 'anna', '/?project=AR2025&tab=members')
  const traces = page.getByTestId('members-trace')
  await expect(traces.locator('tbody tr').first()).toBeVisible()
  await expect(traces.locator('th.group')).toContainText('computed in this project')
  const tags = traces.getByTestId('trace-scope')
  expect(await tags.count()).toBe(await traces.locator('tbody tr').count())
  await expect(tags.first()).toHaveText('· this project')
})

test('claims: a proposed claim is pending until the head of sustainability decides, with a reason', async ({ page, request }) => {
  await request.post('/api/__mock/state', { data: { reset: true } })
  await login(page, 'anna', '/claims')
  await page.getByTestId('propose-claim').click()
  await page.getByTestId('proposal-text').fill('The W-34DF is ready for methanol.')
  await page.getByTestId('proposal-submit').click()
  await expect(page.getByTestId('claim-table')).toContainText('The W-34DF is ready for methanol.')
  await expect(page.getByTestId('claim-source')).toContainText('Proposed by anna')
  await expect(page.getByTestId('approve-claim')).toBeDisabled()               // analysts cannot decide
  await page.context().clearCookies()
  await login(page, 'henrik', '/claims?claim=AC01')
  await page.getByTestId('approve-claim').click()
  await expect(page.getByRole('alert')).toHaveText('A reason is required.')
  await page.getByTestId('claim-reason').fill('validated by R&D')
  await page.getByTestId('approve-claim').click()
  await expect(page.getByTestId('claim-decided')).toContainText('approved by henrik')
  await page.goto('/audit')
  await expect(page.getByText('validated by R&D')).toBeVisible()
})
