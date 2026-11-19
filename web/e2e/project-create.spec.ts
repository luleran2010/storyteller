import { expect, test } from '@playwright/test'
import { login } from './helpers'

test.beforeEach(async ({ request }) => {
  await request.post('/api/__mock/state', { data: { reset: true } })
})

test('new project: the id follows the name, the rules preview their members, and the project opens after creating', async ({ page }) => {
  await login(page, 'sara', '/?scope=all')
  await page.getByTestId('new-project').click()
  const dialog = page.getByRole('dialog', { name: 'New project' })
  await dialog.getByTestId('np-name').fill('Tender T4: BalticGrid power plant')
  await expect(dialog.getByTestId('np-id')).toHaveValue('T4')
  await dialog.getByTestId('np-kind').fill('tender')
  await dialog.getByTestId('np-paths').fill('sales/*power_plant*')
  await expect(dialog.getByTestId('np-preview')).toContainText('1 document')
  await dialog.getByRole('checkbox', { name: 'Methodology note' }).first().check()
  await expect(dialog.getByTestId('np-preview')).toContainText('shared doc type methodology_note')

  // an id that exists is refused before saving
  await dialog.getByTestId('np-id').fill('T1')
  await expect(dialog.getByRole('alert')).toContainText('already a project T1')
  await expect(dialog.getByTestId('np-create')).toBeDisabled()
  await dialog.getByTestId('np-id').fill('T4')

  await dialog.getByTestId('np-create').click()
  await expect(page).toHaveURL(/project=T4/)
  await expect(page.getByRole('heading', { name: 'Tender T4: BalticGrid power plant' })).toBeVisible()
  await page.goto('/audit')
  await expect(page.getByTestId('audit-table')).toContainText('project.create')
})

test('the auditor cannot create a project', async ({ page }) => {
  await login(page, 'aud', '/?scope=all')
  await expect(page.getByTestId('new-project')).toBeDisabled()
})
