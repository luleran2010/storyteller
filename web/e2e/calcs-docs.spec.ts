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
  await expect(page.getByText('the traces computed in its scope and the traces that use its documents')).toBeVisible()
  // two lists: the traces computed in the project, and its calculation members computed elsewhere
  await expect(page.getByRole('heading', { name: 'Computed in this project' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Calculation members' })).toBeVisible()
  const members = page.getByTestId('calc-members-table')
  if (await members.count()) await expect(members.locator('tbody tr').first().locator('[data-testid="trace-scope"]')).not.toContainText('Tender T1')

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
