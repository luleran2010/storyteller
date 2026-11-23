import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { GLOSSARY, GO_KEYS, GUIDES, SECTION, STAGES, STATUS_TERM } from '@/lib/guide'
import { addRecent, loadRecent, recentItems, recentKind } from '@/lib/recent'
import { dismissAllTips, dismissTip, resetTips, tipSeen } from '@/lib/tips'
import { useSession } from '@/stores/session'

describe('guide content (help drawer, page tips, sidebar groups)', () => {
  it('has a guide for every page a section points to, and for the project overview', () => {
    for (const page of new Set(Object.values(SECTION))) expect(GUIDES[page], page).toBeDefined()
    expect(GUIDES.project).toBeDefined()
  })
  it('groups every workflow page once, and only pages with a guide', () => {
    const pages = STAGES.flatMap(s => s.pages)
    expect(new Set(pages).size).toBe(pages.length)
    for (const p of pages) expect(GUIDES[p], p).toBeDefined()
  })
  it('defines every term a guide or a status badge refers to', () => {
    for (const [page, g] of Object.entries(GUIDES)) for (const term of g.terms ?? []) expect(GLOSSARY[term], `${page}: ${term}`).toBeTruthy()
    for (const term of Object.values(STATUS_TERM)) expect(GLOSSARY[term], term).toBeTruthy()
  })
  it('only links "next" steps and g-shortcuts to pages that exist', () => {
    const pages = new Set(Object.keys(SECTION))
    for (const g of Object.values(GUIDES)) for (const n of g.next ?? []) expect(pages.has(n.to), n.to).toBe(true)
    for (const name of Object.values(GO_KEYS)) expect(pages.has(name), name).toBe(true)
  })
})

describe('recent items (search box)', () => {
  beforeEach(() => { localStorage.clear(); loadRecent('u1') })
  it('keeps the newest first, without duplicates, at most eight', () => {
    for (let i = 0; i < 10; i++) addRecent('u1', { kind: 'document', label: `doc ${i}`, path: `/documents/${i}` })
    addRecent('u1', { kind: 'document', label: 'doc 3', path: '/documents/3' })
    expect(recentItems.value).toHaveLength(8)
    expect(recentItems.value[0].path).toBe('/documents/3')
    expect(recentItems.value.filter(r => r.path === '/documents/3')).toHaveLength(1)
    loadRecent('u1')
    expect(recentItems.value[0].label).toBe('doc 3')
    loadRecent('u2')
    expect(recentItems.value).toEqual([])
  })
  it('records detail pages only', () => {
    expect(recentKind('document', false, true)).toBe('document')
    expect(recentKind('chat', false, false)).toBeNull()
    expect(recentKind('chat', false, true)).toBe('chat')
    expect(recentKind('overview', true, false)).toBe('project')
    expect(recentKind('overview', false, false)).toBeNull()
    expect(recentKind('facts', false, false)).toBeNull()
  })
})

describe('page tips', () => {
  beforeEach(() => localStorage.clear())
  it('are hidden per user and page, all at once, and shown again after a reset', () => {
    expect(tipSeen('u1', 'facts')).toBe(false)
    dismissTip('u1', 'facts')
    expect(tipSeen('u1', 'facts')).toBe(true)
    expect(tipSeen('u2', 'facts')).toBe(false)
    dismissAllTips('u1', ['calcs', 'issues'])
    expect(tipSeen('u1', 'calcs') && tipSeen('u1', 'issues') && tipSeen('u1', 'facts')).toBe(true)
    resetTips('u1')
    expect(tipSeen('u1', 'facts')).toBe(false)
  })
})

describe('disabled-action reasons', () => {
  beforeEach(() => setActivePinia(createPinia()))
  it('name the role and the roles that may', () => {
    const session = useSession()
    session.user = { id: 'aino', name: 'Aino Auditor', role: 'auditor' } as never
    expect(session.can('calc')).toBe(false)
    const why = session.whyNot('calc')
    expect(why).toContain('Auditor (read-only)')
    expect(why).toContain('run calculations')
    expect(why).toContain('Sustainability analyst')
    expect(session.whyNot('approve', 'approve this narrative')).toBe(
      'Your role (Auditor (read-only)) may not approve this narrative. Allowed for: Head of sustainability.')
  })
})
