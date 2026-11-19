import { expect, test } from '@playwright/test'
import { login } from './helpers'

test.beforeEach(async ({ request }) => {
  await request.post('/api/__mock/state', { data: { reset: true } })
})

test('new project: the id follows the name, an existing id is refused, and the project opens after creating', async ({ page }) => {
  await login(page, 'sara', '/?scope=all')
  await page.getByTestId('new-project').click()
  const dialog = page.getByRole('dialog', { name: 'New project' })
  await dialog.getByTestId('np-name').fill('Tender T4: BalticGrid power plant')
  await expect(dialog.getByTestId('np-id')).toHaveValue('T4')
  await dialog.getByTestId('np-kind').fill('tender')
  await dialog.getByTestId('np-add-entity').selectOption('W-46F')
  await expect(dialog.getByTestId('np-entities')).toContainText('W-46F')
  // only name, id, kind, period, aliases and entities are offered: no paths, document types or preview
  await expect(dialog.getByTestId('np-paths')).toHaveCount(0)
  await expect(dialog.getByRole('checkbox')).toHaveCount(0)
  await expect(dialog.getByTestId('np-preview')).toHaveCount(0)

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
