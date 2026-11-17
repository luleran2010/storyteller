import type { Page } from '@playwright/test'

export async function login(page: Page, user = 'anna', path = '/') {
  await page.goto(`/login?next=${encodeURIComponent(path)}`)
  await page.getByTestId(`login-${user}`).click()
  await page.waitForURL(url => !url.pathname.startsWith('/login'))
}
