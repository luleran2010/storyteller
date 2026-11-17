// Captures every designed screen state from the mock app (npm run dev:mock on :5174) at 1440 x 900:
// a PNG and a structural outline (regions, headings, controls, table headers, tabs, badges) per state.
// Used for the design audit (web/DESIGN_AUDIT.md). Usage: node scripts/capture-screens.mjs <outDir> [filter]
import { chromium } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const out = process.argv[2] ?? 'capture'
const only = process.argv[3]
mkdirSync(out, { recursive: true })
const base = 'http://localhost:5174'

const browser = await chromium.launch({ channel: process.env.PW_CHANNEL ?? 'msedge' })
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
await ctx.addInitScript(() => { try { localStorage.setItem('st:theme', 'light') } catch { /* */ } })
const page = await ctx.newPage()

async function mock(data) { await page.request.post(base + '/api/__mock/state', { data }) }
async function login(user = 'anna', path = '/') {
  await ctx.clearCookies()
  await page.goto(`${base}/login?next=${encodeURIComponent(path)}`)
  await page.getByTestId(`login-${user}`).click()
  await page.waitForURL(u => !u.pathname.startsWith('/login'))
  await page.waitForLoadState('networkidle')
}
async function go(path) { await page.goto(base + path); await page.waitForLoadState('networkidle'); await page.waitForTimeout(300) }
async function ask(q) { await page.getByTestId('chat-input').fill(q); await page.getByTestId('send').click() }

function outline() {
  const lines = []
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' }
  const txt = el => (el.innerText || el.value || el.getAttribute('placeholder') || el.getAttribute('aria-label') || el.title || '').replace(/\s+/g, ' ').trim().slice(0, 90)
  const geo = el => { const r = el.getBoundingClientRect(); return `@${Math.round(r.x)},${Math.round(r.y)} ${Math.round(r.width)}x${Math.round(r.height)}` }
  const regions = [['TOPBAR', 'header.topbar, .topbar'], ['SIDEBAR', 'aside.sidebar, .sidebar'], ['MAIN', 'main'], ['EVIDENCE', '[data-testid="evidence-panel"]'], ['DIALOG', '[role="dialog"], dialog[open]'], ['TOOLTIP', '[role="tooltip"]'], ['LISTBOX', '[role="listbox"]']]
  const seen = new Set()
  for (const [name, sel] of regions) {
    for (const root of document.querySelectorAll(sel)) {
      if (!vis(root) || seen.has(root)) continue
      seen.add(root)
      lines.push(`== ${name} ${geo(root)}`)
      if (name === 'SIDEBAR') { lines.push('  ' + txt(root)); continue }
      const items = root.querySelectorAll('h1,h2,h3,h4,button,a,input,select,textarea,th,[role=tab],.badge,.chip,.cite,label,[role=option],[data-testid]')
      const done = new Set()
      for (const el of items) {
        if (!vis(el) || done.has(el)) continue
        if ([...done].some(d => d.contains(el) && d.matches('button,a,th,.badge,.chip,.cite,[role=option]'))) continue
        done.add(el)
        let kind = el.tagName.toLowerCase()
        if (el.getAttribute('role') === 'tab') kind = 'tab' + (el.getAttribute('aria-selected') === 'true' ? '*' : '')
        else if (el.classList.contains('badge')) kind = 'badge'
        else if (el.classList.contains('cite')) kind = 'cite'
        else if (el.classList.contains('chip')) kind = 'chip'
        if (kind === 'select') kind = `select[${[...el.options].map(o => o.text).slice(0, 6).join('|')}]`
        if (kind === 'input') kind = `input:${el.type}`
        const tid = el.dataset.testid ? `#${el.dataset.testid}` : ''
        const t = txt(el)
        if (kind === 'label' || (kind.startsWith('div') || kind === 'span' || kind === 'p' || kind === 'section' || kind === 'li' || kind === 'tr' || kind === 'td')) {
          if (!tid) continue
        }
        lines.push(`  ${kind}${tid} "${t}" ${geo(el)}`)
      }
    }
  }
  return lines.join('\n')
}

async function snap(name) {
  if (only && !name.startsWith(only)) return
  await page.waitForTimeout(250)
  await page.screenshot({ path: join(out, name + '.png') })
  writeFileSync(join(out, name + '.txt'), `# ${name}  ${page.url().replace(base, '')}\n` + await page.evaluate(outline))
  console.log('captured', name)
}

await mock({ reset: true, delay: 1 })
await login('anna', '/documents?scope=all')
await go('/documents?scope=all'); await snap('S1a-documents-all')
await page.getByTestId('project-switcher').click(); await snap('S1b-switcher-open'); await page.keyboard.press('Escape')
await go('/documents?project=T1'); await snap('S1c-documents-T1')

await go('/chat?scope=all'); await snap('S2a-chat-empty')
await mock({ delay: 120 })
await ask('What is the Scope 1 and Scope 2 total for 2025?')
await page.waitForTimeout(1500); await snap('S2b-chat-streaming')
await mock({ delay: 1 })
await page.getByTestId('answer').last().locator('.cite-value').first().waitFor()
await page.waitForTimeout(3000)
await page.getByTestId('chat-input').waitFor({ state: 'visible' })
await page.waitForFunction(() => !document.querySelector('[data-testid="stop"]'), null, { timeout: 30000 }).catch(() => {})
await snap('S2c-chat-answer')
await page.getByTestId('answer').last().locator('.cite-value').first().hover(); await snap('S2d-chat-tooltip')
await page.getByTestId('answer').last().locator('.cite-value').first().click(); await page.waitForTimeout(500); await snap('S3a-evidence-trace-step')
const panel = page.getByTestId('evidence-panel')
await panel.getByTestId('depends-on').first().click(); await page.waitForTimeout(400)
await panel.getByTestId('depends-on').first().click().catch(() => {}); await page.waitForTimeout(400)
await panel.locator('.card').first().click().catch(() => {}); await page.waitForTimeout(500); await snap('S3b-evidence-document')
await go('/chat?scope=all')
await ask('How did Category 11 change between methodology v2 and v3?')
await page.getByTestId('answer').last().locator('.flag-btn').first().waitFor({ timeout: 30000 })
await page.waitForTimeout(1500)
await page.getByTestId('answer').last().locator('.flag-btn').first().click(); await page.waitForTimeout(500); await snap('S3c-evidence-flag')

const SCOPE12 = 'scope12_operations:181af69ef1dc'
await go('/calcs?scope=all'); await snap('X-calcs-list')
await go(`/calcs/${encodeURIComponent('cat11_use_phase:215b4ccbcd41')}?scope=all`); await snap('S4a-trace-explanation')
await go(`/calcs/${encodeURIComponent('cat11_use_phase:215b4ccbcd41')}?project=T1&tab=inputs`); await snap('S4b-trace-inputs-T1')
await go(`/calcs/${encodeURIComponent(SCOPE12)}?scope=all&tab=compare`); await snap('S4d-trace-compare')

await go('/narratives?scope=all'); await snap('S5a-narratives-list')
await go('/narratives?project=T1&new=1'); await snap('S5b-narrative-request')
await go('/narratives/405c9d89d2a5?project=T1'); await snap('S6a-narrative-draft')
await page.getByRole('button', { name: 'Back to content plan' }).click(); await page.waitForTimeout(800); await snap('S5c-narrative-plan')
await go('/narratives/8554b821f09a?project=T1'); await snap('S6e-narrative-approved')
await login('henrik', '/narratives/405c9d89d2a5')
await go('/narratives/405c9d89d2a5?project=T1'); await snap('S6b-narrative-review')
await page.getByTestId('approve').click().catch(() => {}); await page.waitForTimeout(400); await snap('S6c-approval-dialog')
for (const box of await page.getByTestId('approve-dialog').locator('textarea').all()) await box.fill('The method change is disclosed in the cover letter.')
await snap('S6d-approval-filled')
await page.keyboard.press('Escape')
await login('anna', '/projects/T1?project=T1')
for (const tab of ['summary', 'assumptions', 'members', 'rules', 'activity']) {
  await go(`/projects/T1?project=T1&tab=${tab}`); await snap(`S7-project-${tab}`)
}
await go('/issues?scope=all'); await snap('S8a-issues')
await go('/claims?scope=all'); await snap('S8b-claims')
await go('/?scope=all'); await snap('X-overview')
await go('/projects?scope=all'); await snap('X-projects')
await go('/settings?scope=all'); await snap('X-settings')
await go('/audit?scope=all'); await snap('X-audit')
await go('/documents/' + 'facilities/energy_F1_Ostrobothnia_Engine_Works_2025.xlsx'.split('/').map(encodeURIComponent).join('/') + '?scope=all'); await snap('X-document')
await page.goto(base + '/login'); await page.context().clearCookies(); await go('/login'); await snap('X-login')
await browser.close()
