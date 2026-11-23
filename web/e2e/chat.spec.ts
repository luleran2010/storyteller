import { expect, test } from '@playwright/test'
import { login } from './helpers'

test.beforeEach(async ({ request }) => {
  await request.post('/api/__mock/state', { data: { delay: 1, reset: true } })
})

async function ask(page: import('@playwright/test').Page, q: string) {
  await page.getByTestId('chat-input').fill(q)
  await page.getByTestId('send').click()
}

test('a recorded stream with a repair and sentence flags renders the underline and messages', async ({ page }) => {
  await login(page, 'anna', '/chat')
  await ask(page, 'How did Category 11 change between methodology v2 and v3?')
  const answer = page.getByTestId('answer').last()
  await expect(answer.locator('.flag-btn').first()).toBeVisible()
  await expect(answer.locator('.flagged').first()).toBeVisible()
  await expect(answer.locator('.st-what_if').first()).toContainText('what-if')
  await expect(page).toHaveURL(/\/chat\/[a-z0-9-]+/)
  // the tooltip gives the check message
  await answer.locator('.flag-btn').hover()
  await expect(page.getByRole('tooltip')).toContainText('C1')
  await expect(page.getByRole('tooltip')).toContainText('across different methods')
  // clicking opens the flag in the evidence panel, with "flag is wrong" feedback
  await answer.locator('.flag-btn').click()
  await expect(page.getByTestId('evidence-title')).toContainText('Sentence flag · C1')
  // "Flag is wrong" is an audited action: it needs a reason
  await page.getByTestId('flag-wrong').click()
  await page.getByTestId('audit-confirm').click()
  await expect(page.getByRole('alert')).toContainText('A reason is required')
  await page.getByTestId('audit-reason').fill('Both values use the same method after the v3 restatement')
  await page.getByTestId('audit-confirm').click()
  await expect(page.getByTestId('flag-wrong')).toBeDisabled()
  // no raw marker is ever shown
  await expect(answer).not.toContainText('{{')
})

test('clicking a number walks down to the source document and back', async ({ page }) => {
  await login(page, 'anna', '/chat')
  await ask(page, 'What is the Scope 1 and Scope 2 total for 2025?')
  const answer = page.getByTestId('answer').last()
  await expect(answer.locator('.cite-value').first()).toHaveText('18,594 tCO2e')
  await answer.locator('.cite-value').first().hover()
  await expect(page.getByRole('tooltip')).toContainText('scope12_operations v1')
  await answer.locator('.cite-value').first().click()
  const panel = page.getByTestId('evidence-panel')
  await expect(page.getByTestId('evidence-title')).toContainText('Scope 1 emissions')
  await expect(page).toHaveURL(/ev=/)
  await panel.getByTestId('depends-on').filter({ hasText: 'F1 Scope 1' }).click()
  await expect(page.getByTestId('evidence-title')).toHaveText('F1 Scope 1')
  await panel.getByTestId('depends-on').filter({ hasText: 'F1 natural gas' }).click()
  await expect(page.getByTestId('evidence-title')).toHaveText('F1 natural gas')
  await expect(panel).toContainText('Natural gas (MWh): 18500')
  await panel.locator('.card').first().click()
  await expect(page.getByTestId('evidence-title')).toContainText('energy_F1_Ostrobothnia')
  await expect(panel).toContainText('current')
  // back-stack: document -> input -> site -> headline
  for (const title of ['F1 natural gas', 'F1 Scope 1', 'Scope 1 emissions']) {
    await page.getByTestId('evidence-back').click()
    await expect(page.getByTestId('evidence-title')).toContainText(title)
  }
})

test('stop aborts the running answer and re-enables the input', async ({ page, request }) => {
  await login(page, 'anna', '/chat')
  await request.post('/api/__mock/state', { data: { delay: 200 } })
  await ask(page, 'What is the Scope 1 total?')
  await expect(page.getByTestId('chat-input')).toBeDisabled()
  await page.getByTestId('stop').click()
  await expect(page.getByTestId('answer').last()).toContainText('Stopped')
  await expect(page.getByTestId('chat-input')).toBeEnabled()
})

test('a project focus sets the conversation scope; the admin role cannot chat', async ({ page }) => {
  await login(page, 'sara', '/chat?focus=project:T1')
  await expect(page.getByTestId('focus-chip')).toContainText('Tender T1')
  await ask(page, 'What is the Scope 1 total?')
  await expect(page.getByTestId('answer').last().locator('.cite-value').first()).toBeVisible()
  await page.getByTestId('conv-filter').selectOption('T1')
  await expect(page.locator('.conv-list li')).toHaveCount(1)

  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.getByTestId('login-admin').click()
  await expect(page.getByTestId('user-name')).toHaveText('Admin')
  await page.goto('/chat')
  await expect(page.getByTestId('chat-input')).toBeDisabled()
})

test('the evidence drawer overlays the page: another number switches it, a click elsewhere closes it', async ({ page }) => {
  await login(page, 'anna', '/chat')
  await ask(page, 'What is the Scope 1 and Scope 2 total for 2025?')
  const answer = page.getByTestId('answer').last()
  const main = page.locator('main.main')
  const width = (await main.boundingBox())!.width
  await answer.locator('.cite-value').first().click()
  const panel = page.getByTestId('evidence-panel')
  await expect(panel).toBeVisible()
  expect((await main.boundingBox())!.width).toBe(width)                  // the page keeps its layout
  const first = new URL(page.url()).searchParams.get('ev')
  await answer.locator('.cite-value').nth(1).click()                      // another number switches the drawer
  await expect(panel).toBeVisible()
  await expect.poll(() => new URL(page.url()).searchParams.get('ev')).not.toBe(first)
  await panel.locator('header.head').click()                              // inside: stays open
  await expect(panel).toBeVisible()
  await page.getByTestId('chat-input').click()                             // elsewhere: closes
  await expect(panel).toHaveCount(0)
  await expect(page).not.toHaveURL(/[?&]ev=/)
})

test('the open conversation stays in the list when the project filter leaves it out', async ({ page }) => {
  await login(page, 'anna', '/chat')
  await ask(page, 'What is the Scope 1 and Scope 2 total for 2025?')
  await expect(page.getByTestId('answer').last().locator('.cite-value').first()).toBeVisible()
  await page.getByTestId('conv-filter').selectOption('T1')
  const outside = page.getByTestId('conv-outside')
  await expect(outside).toContainText('company level · not in this filter')
  await expect(outside.locator('a')).toHaveAttribute('aria-current', 'page')
})

test('in a project the focus picker offers only the project calculations, entities and documents; no project kind', async ({ page }) => {
  await login(page, 'anna', '/chat?project=T1')
  await page.getByRole('button', { name: /Ask about/ }).click()
  const kind = page.getByRole('combobox', { name: 'Kind' })
  const item = page.getByTestId('focus-item')
  await expect(kind.locator('option')).toHaveText(['Calculation', 'Document', 'Entity', 'Narrative'])   // no Project
  await expect(item.locator('option')).toHaveCount(1)                       // T1 has no calculations yet
  await expect(item.locator('option').first()).toHaveText(/^No calculations in .+ yet$/)
  // entities and documents follow the same project
  await kind.selectOption('entity')
  await expect(item).toContainText('K1 · NordShip AS')
  await expect(item).not.toContainText('V01 · Nordic Tern')
  await kind.selectOption('document')
  await expect.poll(async () => item.locator('option').count()).toBeGreaterThan(1)
  const docs = await item.locator('option').count()
  // without a project, everything is offered
  await page.goto('/chat?scope=all')
  await page.getByRole('button', { name: /Ask about/ }).click()
  await expect.poll(async () => page.getByTestId('focus-item').locator('option').count()).toBeGreaterThan(5)
  await page.getByRole('combobox', { name: 'Kind' }).selectOption('document')
  await expect.poll(async () => page.getByTestId('focus-item').locator('option').count()).toBeGreaterThan(docs)
})

test('the project chip follows the top bar before the first message and rescopes the conversation', async ({ page }) => {
  await login(page, 'sara', '/chat?scope=all')
  const chip = page.getByTestId('chat-project')
  await expect(chip).toContainText('No project')                       // All projects: no project
  await page.goto('/chat?project=T1')
  await expect(chip).toContainText('Tender T1')                        // a project in the top bar: that project
  await chip.locator('select').selectOption('T2')                      // changed here, it wins over the top bar
  await ask(page, 'What is the Scope 1 total?')
  await expect(page.getByTestId('answer').last()).toBeVisible()
  const cid = page.url().split('/chat/')[1].split('?')[0]
  const conv = async () => (await (await page.context().request.get(`/api/conversations/${cid}`)).json()).project_id
  expect(await conv()).toBe('T2')
  await chip.locator('select').selectOption('')                        // in a conversation: rescoped for the next message
  await expect(chip).toContainText('No project')
  await expect.poll(conv).toBeNull()
})
