// The marker grammar is shared with the backend (plan 4.2): every marker in the backend's consistency fixtures
// must parse, with the same parts the Python regex extracts.
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { findMarkers, parseMarker } from '@/lib/markers'

const fixtures = JSON.parse(readFileSync(resolve(process.cwd(), '../tests/fixtures/consistency/fixtures.json'), 'utf8'))

describe('marker grammar', () => {
  it('parses every marker of the backend fixtures', () => {
    for (const m of Object.keys(fixtures.markers)) expect(parseMarker(m), m).not.toBeNull()
  })

  it('finds the markers inside every fixture case text', () => {
    for (const c of fixtures.cases) {
      for (const f of findMarkers(c.text)) {
        expect(parseMarker(f.raw), `${c.id}: ${f.raw}`).not.toBeNull()
        expect(c.text.slice(f.start, f.end)).toBe(f.raw)
      }
    }
  })

  it('splits markers into their parts', () => {
    expect(parseMarker('{{cat11:v3::co2e_total}}')).toMatchObject({ kind: 'step', trace: 'cat11:v3', step: 'co2e_total' })
    expect(parseMarker('{{ cat11:v2 > cat11:v3 :: co2e_total% }}'))
      .toMatchObject({ kind: 'change', a: 'cat11:v2', b: 'cat11:v3', step: 'co2e_total', pct: true })
    expect(parseMarker('{{fact:product.W-32DF.sfoc@100}}'))
      .toMatchObject({ kind: 'fact', key: 'product.W-32DF.sfoc@100', project: null, alt: null })
    expect(parseMarker('{{fact:T1/vessel.V20.running_hours}}'))
      .toMatchObject({ kind: 'fact', key: 'vessel.V20.running_hours', project: 'T1' })
    expect(parseMarker('{{fact:supplier.S12.pcf~2}}')).toMatchObject({ kind: 'fact', alt: 2 })
    expect(parseMarker('[meetings/2025-08-21_assumptions_workshop.txt]'))
      .toMatchObject({ kind: 'document', path: 'meetings/2025-08-21_assumptions_workshop.txt', locator: null })
    expect(parseMarker('[reports/fat.md#4.2 Results]')).toMatchObject({ kind: 'document', locator: '4.2 Results' })
    expect(parseMarker('flag:abc123/s2-C1')).toMatchObject({ kind: 'flag', owner: 'abc123', flagId: 's2-C1' })
    expect(parseMarker('not a marker')).toBeNull()
    expect(parseMarker('[W-32DF]')).toBeNull()
  })
})
