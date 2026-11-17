// CitedText rendering (plan 4.2, 9): markers are never shown, every cited number becomes a chip, uncited numbers are
// greyed, flagged sentences are underlined with an icon. Tested against real recorded answers (mock/streams) and the
// backend's shared consistency fixtures.
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { buildCited } from '@/lib/citedText'
import type { DoneEvent } from '@/api/types'

function done(name: string): DoneEvent {
  const raw = readFileSync(resolve(process.cwd(), `mock/streams/${name}.sse`), 'utf8')
  const events = raw.split('\n').filter(l => l.startsWith('data: ')).map(l => JSON.parse(l.slice(6)))
  return events.find(e => e.type === 'done')
}
function dom(html: string) {
  const d = document.createElement('div')
  d.innerHTML = html
  return d
}
const fixtures = JSON.parse(readFileSync(resolve(process.cwd(), '../tests/fixtures/consistency/fixtures.json'), 'utf8'))

describe('CitedText with real answers', () => {
  for (const name of ['scope12', 'methods']) {
    it(`${name}: hides markers and turns every cited number into a chip`, () => {
      const d = done(name)
      const out = buildCited({ text: d.text, citations: d.citations, consistency: d.consistency })
      const el = dom(out.html)
      expect(el.textContent).not.toMatch(/\{\{|\}\}/)
      const chips = [...el.querySelectorAll<HTMLElement>('.cite-value')]
      for (const c of d.citations.citations.filter(c => c.written)) {
        expect(chips.some(ch => ch.textContent!.includes(c.written!)), c.written!).toBe(true)
      }
      for (const ch of chips) expect(ch.dataset.marker).toMatch(/^\{\{.+\}\}$/)
    })
  }

  it('scope12: chips include the unit and carry their qualifiers', () => {
    const d = done('scope12')
    const out = buildCited({ text: d.text, citations: d.citations })
    const first = out.chips.find(c => c.kind === 'value')!
    expect(first.text).toBe('18,594 tCO2e')
    expect(first.qualifiers).toMatchObject({ period: '2025', method: 'scope12_operations v1' })
    expect(first.status).toBe('current')
  })

  it('methods: the flagged sentence is underlined once, with one icon listing all three checks', () => {
    const d = done('methods')
    const out = buildCited({ text: d.text, citations: d.citations, consistency: d.consistency })
    expect(out.flags).toHaveLength(1)
    expect(out.flags[0].flags.map(f => f.check)).toEqual(['C1', 'C3', 'C6'])
    const el = dom(out.html)
    expect(el.querySelectorAll('.flag-btn')).toHaveLength(1)
    const underlined = [...el.querySelectorAll('.flagged')].map(n => n.textContent).join('')
    expect(underlined).toContain('In comparison')
    expect(underlined).toContain('higher than the v3 figure')
    expect(underlined).not.toContain('Note that the v2 figure')
  })

  it('methods: what-if values get a text label, not colour alone', () => {
    const d = done('methods')
    const out = buildCited({ text: d.text, citations: d.citations })
    const whatIf = out.chips.filter(c => c.status === 'what_if')
    expect(whatIf.length).toBeGreaterThan(0)
    expect(dom(out.html).querySelector('.st-what_if .cite-label')?.textContent).toContain('what-if')
  })

  it('stale traces colour their chips', () => {
    const d = done('scope12')
    const out = buildCited({ text: d.text, citations: d.citations, staleTraces: new Set(['scope12_operations:181af69ef1dc']) })
    expect(out.chips.filter(c => c.kind === 'value').every(c => c.status === 'stale')).toBe(true)
  })
})

describe('CitedText edge cases', () => {
  it('greys out uncited numbers', () => {
    const text = 'About 14 % of the total comes from vessels operated by one owner.'
    const out = buildCited({ text, citations: { citations: [], uncited: [{ text: '14', start: 6, end: 8 }] } })
    const el = dom(out.html)
    expect(el.querySelector('.cite-uncited')?.textContent).toBe('14')
    expect(el.querySelector('.cite-uncited')?.tagName).toBe('SPAN')
  })

  it('shows placeholder chips for unresolved {{Fn}} references while streaming, then the value', () => {
    const text = 'Scope 1 is {{F1}} in total.'
    expect(dom(buildCited({ text }).html).querySelector('.st-pending')?.textContent).toBe('…')
    const out = buildCited({ text, facts: { F1: { display: '18,594 tCO2e', marker: '{{s12:a::scope1_total}}', label: 'Scope 1', unit: 'tCO2e' } } })
    expect(dom(out.html).querySelector('.cite-value')?.textContent).toBe('18,594 tCO2e')
  })

  it('marks project-assumption values with a label', () => {
    const text = 'The vessel runs 6,000 h {{fact:T1/vessel.V20.running_hours}} per year.'
    const out = buildCited({ text, citations: { uncited: [], citations: [{ marker: '{{fact:T1/vessel.V20.running_hours}}', start: 24, end: 61,
      status: 'ok', written: '6,000', written_start: 16, message: null, auto: false,
      resolved: { marker: '{{fact:T1/vessel.V20.running_hours}}', kind: 'fact', value: '6000', unit: 'h', label: 'Running hours',
        mode: 'value', qualifiers: { project: 'T1' }, status: 'current', sources: [], is_change: false, notes: [] } }] } })
    expect(out.chips[0]).toMatchObject({ text: '6,000 h', status: 'project_assumption' })
    expect(dom(out.html).querySelector('.cite-label')?.textContent).toContain('project assumption')
  })

  it('never renders raw HTML from the text', () => {
    const out = buildCited({ text: 'Hello <img src=x onerror=alert(1)> **bold**' })
    expect(out.html).not.toContain('<img')
    expect(out.html).toContain('<strong>bold</strong>')
  })

  it('keeps bullets intact when a flagged sentence starts a list item', () => {
    const text = '- First item is fine.\n- Second item went up {{fact:a.b}}.'
    const out = buildCited({ text, consistency: { ok: false, flags: [{ id: 's2-C3', start: 22, end: 56, check: 'C3', message: 'm', facts: [] }] } })
    const el = dom(out.html)
    expect(el.querySelectorAll('li')).toHaveLength(2)
    expect(el.querySelectorAll('li')[1].querySelector('.flagged')).not.toBeNull()
  })

  it('renders every backend consistency fixture without showing a marker', () => {
    for (const c of fixtures.cases) {
      const out = buildCited({ text: c.text, consistency: { ok: false, flags: [{ id: 's1-C1', start: 0, end: c.text.length, check: 'C1', message: 'x', facts: [] }] } })
      const el = dom(out.html)
      expect(el.textContent, c.id).not.toMatch(/\{\{|\}\}/)
      expect(el.querySelector('.flagged'), c.id).not.toBeNull()
    }
  })
})
