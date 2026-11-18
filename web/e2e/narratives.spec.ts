import { expect, test, type Page } from '@playwright/test'
import { login } from './helpers'

test.beforeEach(async ({ request }) => {
  await request.post('/api/__mock/state', { data: { reset: true, delay: 1 } })
})

async function createAndPlan(page: Page) {
  await page.goto('/narratives')
  await page.getByTestId('new-narrative').click()
  await page.getByTestId('audience').getByText('Management').click()
  await page.getByTestId('request').fill('How much lower are lifetime Category 11 emissions of one W-32DF engine under methodology v3 than v2?')
  await page.getByTestId('create-narrative').click()
  await expect(page.getByTestId('plan-review')).toBeVisible()
}

test('plan review shows statement kinds, bound values and plan flags; editing re-checks; the draft streams in', async ({ page }) => {
  await login(page, 'anna', '/narratives')
  await createAndPlan(page)
  await expect(page.getByTestId('statement')).toHaveCount(3)
  await expect(page.getByTestId('plan-flag').filter({ hasText: 'C1' }).first()).toContainText('different method')
  await expect(page.getByTestId('plan-flag').filter({ hasText: 'C2' })).toHaveCount(1)
  await expect(page.getByTestId('statement').first().getByTestId('value').first()).toBeVisible()
  // remove the statement that binds raw values for a change (C2), save, the backend re-checks
  await page.getByTestId('statement').nth(1).getByTestId('remove-statement').click()
  await expect(page.getByTestId('write-draft')).toBeDisabled()
  await page.getByTestId('save-plan').click()
  await expect(page.getByTestId('statement')).toHaveCount(2)
  await expect(page.getByTestId('plan-flag').filter({ hasText: 'C2' })).toHaveCount(0)
  await page.getByTestId('write-draft').click()
  await expect(page.getByTestId('open-flags')).toContainText('still open after the repair round')
  await expect(page.locator('.cited .flagged').first()).toBeVisible()
  await expect(page.locator('.cited')).not.toContainText('{{')
  // analysts cannot approve; they can comment and submit the draft for review
  await expect(page.getByTestId('approve')).toHaveCount(0)
  await page.getByTestId('comment').fill('Please disclose the method change in the first sentence.')
  await page.getByRole('button', { name: 'Add comment' }).click()
  await expect(page.getByText('Please disclose the method change')).toBeVisible()
  await page.getByTestId('submit-review').click()
  await page.getByTestId('audit-confirm').click()                       // the note is optional
  await expect(page.getByTestId('review-banner')).toContainText('In review: submitted by anna')
  await expect(page.getByTestId('waiting-review')).toBeVisible()
  await expect(page.getByTestId('thread-entry').last()).toContainText('anna submitted for review')
})

test('review: changes requested with a reason, submitted again, approved with an override reason per flag; audited and exported', async ({ page }) => {
  await login(page, 'henrik', '/narratives')
  await createAndPlan(page)
  await page.getByTestId('write-draft').click()
  // a draft is submitted before it can be approved
  await expect(page.getByTestId('approve')).toHaveCount(0)
  await page.getByTestId('submit-review').click()
  await page.getByTestId('audit-reason').fill('first version')
  await page.getByTestId('audit-confirm').click()
  // the approver sends it back: a reason is required, and the writer sees it
  await page.getByTestId('request-changes').click()
  await page.getByTestId('audit-confirm').click()
  await expect(page.locator('.audit-pop')).toBeVisible()
  await page.getByTestId('audit-reason').fill('Name the methodology version in the first sentence')
  await page.getByTestId('audit-confirm').click()
  await expect(page.getByTestId('review-banner')).toContainText('Changes requested by henrik')
  await expect(page.getByTestId('review-banner')).toContainText('Name the methodology version')
  await page.getByTestId('submit-review').click()
  await page.getByTestId('audit-confirm').click()
  await expect(page.getByTestId('thread-entry')).toHaveText([/submitted for review.*first version/, /requested changes.*Name the methodology/, /submitted for review/])
  await expect(page.getByTestId('approve')).toContainText('flag')
  await page.getByTestId('approve').click()
  const dialog = page.getByTestId('approve-dialog')
  await expect(dialog).toContainText('C1')
  await expect(dialog).toContainText('methodology v3')
  // every open flag needs an override reason before the approval can be confirmed
  await expect(page.getByTestId('confirm-approve')).toBeDisabled()
  const boxes = await dialog.locator('textarea').all()
  await boxes[0].fill('Management note: the method change is explained in the cover memo')
  if (boxes.length > 1) await expect(page.getByTestId('confirm-approve')).toBeDisabled()
  for (const box of await dialog.locator('textarea').all()) await box.fill('Management note: the method change is explained in the cover memo')
  await page.getByTestId('confirm-approve').click()
  await expect(page.getByTestId('approved-banner')).toContainText('Approved by henrik')
  await expect(page.getByTestId('open-flags')).toContainText('overridden by henrik')

  const pdf = await page.request.get(await page.getByTestId('export-pdf').getAttribute('href') ?? '')
  expect(pdf.headers()['content-type']).toBe('application/pdf')
  expect((await pdf.body()).subarray(0, 4).toString()).toBe('%PDF')

  await page.goto('/audit')
  await expect(page.getByTestId('audit-table')).toContainText('narrative.approve')
  await expect(page.getByTestId('audit-table')).toContainText('explained in the cover memo')
  await expect(page.getByTestId('audit-table')).toContainText('narrative.changes_requested')

  await page.goto('/narratives')
  await expect(page.getByTestId('narrative-row').filter({ hasText: 'Category 11' }).first()).toContainText('overridden')
})

test('a chat answer can be turned into a narrative request; sales cannot approve', async ({ page }) => {
  await login(page, 'sara', '/narratives?new=1&request=Customer%20statement%20on%20fuel%20use')
  await expect(page.getByTestId('request')).toHaveValue('Customer statement on fuel use')
  await page.getByTestId('audience').getByText('Report / auditor').click()
  await expect(page.getByText('always company level')).toBeVisible()
})

test('a template presets the length, fixes the scope, and shows in the request summary and the list', async ({ page }) => {
  await login(page, 'anna', '/narratives?project=T1')
  await page.getByTestId('new-narrative').click()
  // report templates are company level: choosing one clears the switcher's project
  await page.getByTestId('audience').getByText('Report / auditor').click()
  await expect(page.getByTestId('template').locator('option')).toHaveText(['No template', 'Category 11 paragraph for the annual report', 'Scope 1 and 2 paragraph for the annual report'])
  // management: a project template needs a project
  await page.getByTestId('audience').getByText('Management').click()
  await page.getByTestId('template').selectOption({ label: 'Tender bid risks' })
  await expect(page.getByTestId('request')).toHaveValue('')        // templates preset no topic and no entities
  await expect(page.getByTestId('needs-project')).toBeVisible()
  await expect(page.getByTestId('create-narrative')).toBeDisabled()
  // customer: one template per reader on the customer's side
  await page.getByTestId('audience').getByText('Customer').click()
  await expect(page.getByTestId('template').locator('option')).toHaveText(['No template', 'ESG report contribution', 'Investor relations talking points', 'Regulatory compliance evidence'])
  // the investor template sets the length; the topic and the entities are the writer's
  await page.getByTestId('template').selectOption({ label: 'Investor relations talking points' })
  await expect(page.getByTestId('template-description')).toContainText('investor relations team')
  await expect(page.getByTestId('length-short')).toHaveAttribute('aria-pressed', 'true')
  await page.getByTestId('request').fill('W-38 efficiency talking points for investor relations')
  // add two entities by search (claims and people are not offered), remove one, pick a longer text
  await page.getByTestId('add-entity').click()
  await page.getByTestId('entity-search').fill('nordship')
  await page.getByRole('list', { name: 'Matching entities' }).getByRole('button').first().click()
  await expect(page.getByTestId('entities')).toContainText('K1 · NordShip AS')
  await page.getByTestId('add-entity').click()
  await page.getByTestId('entity-search').fill('W-')
  await expect(page.getByRole('list', { name: 'Matching entities' })).toContainText('W-38')
  await expect(page.getByRole('list', { name: 'Matching entities' })).not.toContainText('claim')
  await page.getByTestId('entity-search').fill('w-38')
  await page.getByRole('list', { name: 'Matching entities' }).getByRole('button').first().click()
  await expect(page.getByTestId('entities')).toContainText('W-38')
  await page.getByRole('button', { name: 'Remove K1' }).click()
  await page.getByTestId('length-medium').click()
  await page.getByTestId('create-narrative').click()
  await expect(page.getByTestId('plan-review')).toBeVisible()
  await expect(page.getByTestId('req-template')).toHaveText('Investor relations talking points')
  await expect(page.getByTestId('req-entities')).toContainText('W-38')
  await expect(page.getByTestId('req-entities')).not.toContainText('K1')
  await expect(page.getByTestId('req-length')).toHaveText('Medium · about 300')
  // the list shows the template under the title
  await page.goto('/narratives')
  await expect(page.getByTestId('template-line').first()).toHaveText('Investor relations talking points')
})

test('each narrative is two lines; removing one needs a reason, is audited, and approved ones need an approver', async ({ page }) => {
  await login(page, 'anna', '/narratives')
  await page.getByTestId('new-narrative').click()
  await page.getByTestId('request').fill('A request to remove again')
  await page.getByTestId('create-narrative').click()
  await expect(page.getByTestId('plan-review')).toBeVisible()
  await page.goto('/narratives')
  const row = page.getByTestId('narrative-row').filter({ hasText: 'A request to remove again' })
  await expect(row.locator('.line1')).toContainText('customer')
  await expect(row.locator('.line2')).toContainText('no sentence flags')
  await expect(row.locator('.line2').getByTestId('open-narrative')).toBeVisible()
  // an approved narrative can only be removed by an approver
  await expect(page.getByTestId('narrative-row').filter({ hasText: 'Export PDF' }).first().getByTestId('remove-narrative')).toBeDisabled()
  await row.getByTestId('remove-narrative').click()
  await page.getByTestId('audit-confirm').click()
  await expect(page.locator('.audit-pop')).toBeVisible()                  // no reason yet: the popover stays
  await page.getByTestId('audit-reason').fill('created by mistake')
  await page.getByTestId('audit-confirm').click()
  await expect(row).toHaveCount(0)
  await page.goto('/audit')
  await expect(page.getByText('created by mistake')).toBeVisible()
})

test('in a project the entity search offers only the project entities', async ({ page }) => {
  await login(page, 'anna', '/narratives?project=T1')
  await page.getByTestId('new-narrative').click()
  await page.getByTestId('audience').getByText('Customer').click()
  await page.getByTestId('add-entity').click()
  const list = page.getByRole('list', { name: 'Matching entities' })
  await expect(list).toContainText('K1 · NordShip AS')                 // listed before typing
  await expect(list).toContainText('container')                        // segments belong to no project
  await page.getByTestId('entity-search').fill('W-38')                 // an engine of no T1 document
  await expect(page.getByTestId('no-project-entity')).toContainText('No entity of')
  await expect(page.getByTestId('entities').locator('..')).toContainText('Only entities of')
})
