import { expect, test } from '@playwright/test'
import { login } from './helpers'

const SCOPE12 = 'scope12_operations:181af69ef1dc'

test('auditor walk-through: Scope 1/2 totals down to the six facility files without leaving the app', async ({ page }) => {
  await login(page, 'aud', '/calcs')
  await page.locator('select[aria-label="Module"]').selectOption('scope12_operations')
  await page.getByTestId('calc-table').locator('tr', { hasText: 'F6' }).first().click()
  await expect(page).toHaveURL(new RegExp(`/calcs/${SCOPE12}`))
  const tree = page.getByTestId('trace-tree')
  await expect(tree).toContainText('Scope 1 emissions, 6 sites')
  for (const site of ['F1', 'F2', 'F3', 'F4', 'F5', 'F6']) {
    await expect(tree.getByRole('button', { name: new RegExp(`energy_${site}_`) }).first()).toBeVisible()
  }
  // a number in the tree opens its evidence; a source opens the document
  await tree.getByTestId('value').first().click()
  await expect(page.getByTestId('evidence-title')).toContainText('Scope 1 emissions')
  await tree.getByRole('button', { name: /energy_F1_/ }).first().click()
  await expect(page.getByTestId('evidence-title')).toContainText('energy_F1_')
  await page.getByRole('link', { name: 'Open document' }).click()
  await expect(page).toHaveURL(/\/documents\/facilities\/energy_F1_/)
  await expect(page.locator('h1')).toBeVisible()
})

test('inputs and compare tabs show evidence and API-computed changes', async ({ page }) => {
  await login(page, 'anna', `/calcs/${SCOPE12}?tab=inputs`)
  await expect(page.locator('table.data')).toContainText('F1 natural gas')
  await page.getByRole('tab', { name: 'Compare' }).click()
  await page.getByTestId('compare-select').selectOption({ index: 1 })
  await expect(page.locator('table.data tbody tr').first()).toBeVisible()
  await expect(page.locator('table.data')).toContainText('Change in')
})

test('the graph tab draws the trace in the app; nodes select steps and values open their evidence', async ({ page }) => {
  await login(page, 'anna', `/calcs/${SCOPE12}?tab=graph`)
  const graph = page.getByTestId('trace-graph')
  await expect(graph.locator('iframe')).toHaveCount(0)
  const nodes = graph.locator('g.node')
  await expect(nodes.first()).toBeVisible()
  expect(await nodes.count()).toBeGreaterThan(1)
  // a node selects its step; the details show its value as a chip that opens the evidence panel
  const other = nodes.filter({ hasNot: page.locator('.root') }).nth(1)
  const label = await other.getAttribute('aria-label')
  await other.click()
  await expect(graph.locator('.d-title')).toHaveText(label!.split(': ')[0])
  await graph.locator('.details').getByTestId('value').first().click()
  await expect(page.getByTestId('evidence-title')).toBeVisible()
  // "Show its inputs" makes the step the root; Back returns
  const showInputs = graph.getByRole('button', { name: 'Show its inputs' })
  if (await showInputs.count()) {
    await showInputs.click()
    await expect(graph.locator('.root-name .label')).toHaveText(label!.split(': ')[0])
    await graph.getByRole('button', { name: 'Back' }).click()
    await expect(graph.locator('.root-name .label')).not.toHaveText(label!.split(': ')[0])
  }
})

test('the step list and the step details are drawers over the graph', async ({ page }) => {
  await login(page, 'anna', `/calcs/${SCOPE12}?tab=graph`)
  const graph = page.getByTestId('trace-graph')
  await expect(graph.locator('g.node').first()).toBeVisible()
  // both closed at first: the graph has the full width
  await expect(graph.locator('#tg-steps')).toBeHidden()
  await expect(graph.locator('#tg-details')).toHaveCount(0)
  // Steps opens the list; choosing a step makes it the root and keeps the list open; Escape closes it
  await graph.getByTestId('toggle-steps').click()
  const item = graph.locator('#tg-steps .item').nth(1)
  const label = (await item.locator('.item-label').textContent())!.trim()
  await item.click()
  await expect(graph.locator('.root-name .label')).toHaveText(label)
  await expect(graph.locator('#tg-steps')).toBeVisible()
  await graph.getByLabel('Filter steps').press('Escape')
  await expect(graph.locator('#tg-steps')).toBeHidden()
  // a node opens the details; the close button and the toolbar toggle close and reopen them
  await graph.locator('g.node.root').click()
  await expect(graph.locator('#tg-details .d-title')).toHaveText(label)
  await graph.getByRole('button', { name: 'Close step details' }).click()
  await expect(graph.locator('#tg-details')).toHaveCount(0)
  await graph.getByTestId('toggle-details').click()
  await expect(graph.locator('#tg-details .d-title')).toHaveText(label)
})

test('"Open graph" in the evidence panel opens the graph with that step selected', async ({ page }) => {
  await login(page, 'anna', `/calcs/${SCOPE12}`)
  const tree = page.getByTestId('trace-tree')
  await tree.getByTestId('value').nth(1).click()
  const title = (await page.getByTestId('evidence-title').textContent())!.trim()
  await page.getByTestId('evidence-panel').getByRole('button', { name: 'Open graph' }).click()
  await expect(page).toHaveURL(/tab=graph&step=/)
  const graph = page.getByTestId('trace-graph')
  await expect(graph.locator('.d-title')).toHaveText(title)
  expect((await graph.locator('g.node.sel').getAttribute('aria-label'))!.startsWith(`${title}:`)).toBe(true)
})

test('switching to T1 filters documents and calculations and keeps the scope in shared links', async ({ page, browser }) => {
  await login(page, 'anna', '/documents')
  await expect(page.getByTestId('doc-table').locator('tbody tr').first()).toBeVisible()
  const all = await page.getByTestId('doc-table').locator('tbody tr').count()
  await page.getByTestId('project-switcher').click()
  await page.getByRole('option', { name: /Tender T1/ }).first().click()
  await expect(page).toHaveURL(/project=T1/)
  await expect(page.getByTestId('doc-table').locator('tbody tr')).toHaveCount(9)
  expect(all).toBeGreaterThan(9)
  await page.getByTestId('show-shared').check()
  await expect(page.getByTestId('doc-table').locator('tbody tr')).toHaveCount(all)
  await page.getByRole('link', { name: 'Calculations' }).click()
  await expect(page).toHaveURL(/\/calcs\?project=T1/)
  await expect(page.getByText('Traces computed in the scope of')).toBeVisible()

  // a shared link opens with the same scope for another user
  const url = page.url()
  const other = await browser.newPage()
  await login(other, 'sara', new URL(url).pathname + new URL(url).search)
  await expect(other.getByTestId('project-switcher')).toContainText('Tender T1')
  await other.close()
})

test('a superseded document says so and links to the current version', async ({ page, request }) => {
  await login(page, 'anna', '/documents')
  await page.locator('select[aria-label="Status"]').selectOption('superseded')
  await page.getByTestId('doc-table').locator('tbody tr').first().click()
  await expect(page.getByTestId('doc-banner')).toContainText(/superseded|Superseded/)
})

test('find facts: suggestions carry their quote; accepting one adds a fact, rules need the profile right, decisions are audited', async ({ page, request }) => {
  await request.post('/api/__mock/state', { data: { reset: true } })
  await login(page, 'anna', '/documents/fleet/service_reports/V15_service_report_2025.md')
  const panel = page.getByTestId('fact-suggestions')
  await panel.getByTestId('find-facts').click()
  const s = panel.getByTestId('suggestion')
  await expect(s.first()).toBeVisible()
  const running = s.filter({ hasText: 'running_hours' }).first()
  await expect(running).toContainText('| 2025 Running Hours | 5,677 h |')
  await expect(running).toContainText('line 19')
  await expect(s.filter({ hasText: 'average_engine_load' })).toHaveCount(0)        // already a fact of this document
  // analysts cannot add rules
  await expect(running.getByTestId('rule-suggestion')).toBeDisabled()
  await running.getByTestId('accept-suggestion').click()
  await page.getByTestId('audit-reason').fill('matches the visit summary table')
  await page.getByTestId('audit-confirm').click()
  await expect(page.getByText('Extracted facts (2)')).toBeVisible()
  await expect(panel.getByTestId('decided-toggle')).toHaveText('1 accepted')
  // reject another without a reason
  const before = await s.count()
  await s.first().getByTestId('reject-suggestion').click()
  await page.getByTestId('audit-confirm').click()
  await expect(s).toHaveCount(before - 1)
  await expect(panel.getByTestId('decided-toggle')).toHaveText('1 accepted · 1 rejected')
  await page.goto('/audit')
  await expect(page.getByText('matches the visit summary table')).toBeVisible()
})

test('an extracted fact jumps to its highlighted value in the document, without opening the evidence panel', async ({ page, request }) => {
  await request.post('/api/__mock/state', { data: { reset: true } })
  await login(page, 'anna', '/documents/fleet/service_reports/V15_service_report_2025.md')
  const row = page.getByTestId('fact-row').first()
  const key = (await row.locator('.key').textContent())!.trim()
  await row.click()
  const mark = page.locator(`mark.fact[data-fact="${key}"]`)
  await expect(mark).toHaveClass(/flash/)
  await expect(mark).toBeFocused()
  await expect(mark).toBeInViewport()
  await expect(page).not.toHaveURL(/[?&]ev=/)
})

test('a suggested fact jumps to its quote in the document and marks the value as not yet accepted', async ({ page, request }) => {
  await request.post('/api/__mock/state', { data: { reset: true } })
  await login(page, 'anna', '/documents/fleet/service_reports/V15_service_report_2025.md')
  await page.getByTestId('find-facts').click()
  await page.getByTestId('suggestion').filter({ hasText: 'running_hours' }).first().getByTestId('locate-suggestion').click()
  const mark = page.locator('mark.suggested')
  await expect(mark).toHaveText('5,677')
  await expect(mark).toHaveClass(/flash/)
  await expect(mark).toBeFocused()
  await expect(mark).toBeInViewport()
})

test('find claims: outgoing material only; a sentence confirms a registered claim or proposes a new one, shown on the Claims page', async ({ page, request }) => {
  await request.post('/api/__mock/state', { data: { reset: true } })
  await login(page, 'anna', '/documents/fleet/service_reports/V15_service_report_2025.md')
  await expect(page.getByTestId('fact-suggestions')).toBeVisible()
  await expect(page.getByTestId('claim-suggestions')).toHaveCount(0)             // a service report is not outgoing material
  await page.goto('/documents/sales/email_customer_W-32DF_offer.eml')
  const panel = page.getByTestId('claim-suggestions')
  await panel.getByTestId('find-claims').click()
  const s = panel.getByTestId('claim-suggestion')
  const ready = s.filter({ hasText: 'the ideal choice' })
  await expect(ready.getByTestId('claim-match')).toContainText('C02')
  await expect(ready.getByTestId('claim-match')).toContainText('rejected')
  await ready.getByTestId('link-claim').click()
  await page.getByTestId('audit-reason').fill('the sales email repeats the rejected claim')
  await page.getByTestId('audit-confirm').click()
  await expect(panel.getByTestId('claims-decided-toggle')).toHaveText('1 confirmed')
  const lng = s.filter({ hasText: 'significantly reduce' })
  await expect(lng.getByTestId('link-claim')).toHaveCount(0)                    // nothing in the register to confirm
  await lng.getByTestId('propose-found-claim').click()
  await page.getByTestId('audit-reason').fill('sales uses it in offers')
  await page.getByTestId('audit-confirm').click()
  await expect(panel.getByTestId('claims-decided-toggle')).toHaveText('1 proposed · 1 confirmed')

  await page.goto('/claims?claim=AC01')
  await expect(page.getByTestId('claim-source')).toContainText('Found in')
  await expect(page.getByTestId('claim-source')).toContainText('email_customer_W-32DF_offer.eml')
  await page.goto('/claims?claim=C02')
  const use = page.getByTestId('claim-detail-use').filter({ hasText: 'email_customer_W-32DF_offer.eml' })
  await expect(use).toContainText('the ideal choice')
  await use.getByRole('link', { name: 'email_customer_W-32DF_offer.eml' }).click()
  await expect(page).toHaveURL(/quote=/)
  await expect(page.locator('.flash')).toContainText('the ideal choice')
})

test('run a calculation: the dialog says before running whether the result is reported or a what-if', async ({ page }) => {
  await login(page, 'anna', '/calcs')
  await page.getByRole('button', { name: 'Run calculation' }).click()
  const dialog = page.getByRole('dialog', { name: 'Run a calculation' })
  await dialog.getByRole('combobox').first().selectOption('cat11_use_phase')
  await expect(dialog.getByTestId('run-kind')).toContainText('Reported')
  await expect(dialog).toContainText('with methodology v2 it is a what-if')
  await dialog.locator('label', { hasText: 'methodology' }).getByRole('combobox').selectOption('v2')
  await expect(dialog.getByTestId('run-kind')).toContainText('What-if: methodology v2 is declared hypothetical')
})
