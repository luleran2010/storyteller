import { expect, test } from '@playwright/test'
import { login } from './helpers'

test('demo login lists the role accounts and signs in with one click', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveURL(/\/login/)
  await expect(page.getByTestId('login-henrik')).toBeVisible()
  await page.getByTestId('login-anna').click()
  await expect(page.getByTestId('user-name')).toHaveText('Anna Analyst')
})

test('project switcher puts the scope in the URL, labels it and keeps it across screens', async ({ page }) => {
  await login(page)
  // the scope is shown in the switcher (stack icon + "All projects"; briefcase + project name and kind)
  await expect(page.getByTestId('project-switcher')).toContainText('All projects')
  await page.getByTestId('project-switcher').click()
  await page.getByRole('option', { name: /Tender T1/ }).first().click()
  await expect(page).toHaveURL(/project=T1/)
  await expect(page.getByTestId('project-switcher')).toContainText('Tender T1')
  await page.getByRole('link', { name: 'Documents' }).click()
  await expect(page).toHaveURL(/\/documents\?project=T1/)
  await page.getByTestId('project-switcher').click()
  await page.getByRole('option', { name: 'All projects' }).click()
  await expect(page).not.toHaveURL(/project=/)
  await page.getByRole('link', { name: 'Calculations' }).click()
  await expect(page).not.toHaveURL(/project=/)
})

test('a ?project= link wins over the remembered project', async ({ page }) => {
  await login(page)
  await page.getByTestId('project-switcher').click()
  await page.getByRole('option', { name: /Tender T1/ }).first().click()
  await page.goto('/calcs?project=T2')
  await expect(page.getByTestId('project-switcher')).toContainText('Tender T2')
  await page.goto('/claims')     // fresh visit: the last chosen project (T1) is restored
  await expect(page).toHaveURL(/project=T1/)
})
