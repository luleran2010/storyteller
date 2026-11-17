// Citation marker grammar (plan 4.2, BP 5.8). Mirrors storyteller/chat/markers.py MARKER and the document cite pattern
// of storyteller/chat/citations.py. tests/unit/markers.test.ts checks it against the backend's shared fixtures.
//
//   {{trace_id::step_id}}  {{a>b::step_id}}  {{a>b::step_id%}}  {{fact:key}}  {{fact:project/key}}  {{fact:key~2}}
//   [path#locator]                                                         document quote
//   {{F3}}                                                                 chat fact reference while streaming

const ID = String.raw`[A-Za-z0-9_.\-]+(?::[A-Za-z0-9_.\-]+)?`
export const MARKER_SOURCE = String.raw`\{\{\s*(?:fact:([^{}~\s]+?)(?:~(\d+))?|(${ID})(?:\s*>\s*(${ID}))?\s*::\s*([^{}]+?))\s*\}\}`
export const DOC_CITE_SOURCE = String.raw`\[([^\[\]\n#;]+?\.[A-Za-z0-9]{2,5})(?:#([^\[\]\n]*))?\]`
export const FACT_REF_SOURCE = String.raw`\{\{?\s*(F\d+)\s*\}?\}`

export type Marker =
  | { kind: 'fact'; raw: string; key: string; project: string | null; alt: number | null }
  | { kind: 'step'; raw: string; trace: string; step: string }
  | { kind: 'change'; raw: string; a: string; b: string; step: string; pct: boolean }
  | { kind: 'document'; raw: string; path: string; locator: string | null }
  | { kind: 'flag'; raw: string; owner: string; flagId: string }

export function parseMarker(raw: string): Marker | null {
  const s = raw.trim()
  if (s.startsWith('flag:')) {
    const [owner, flagId] = s.slice(5).split('/')
    return owner && flagId ? { kind: 'flag', raw: s, owner, flagId } : null
  }
  const d = new RegExp(`^${DOC_CITE_SOURCE}$`).exec(s)
  if (d) return { kind: 'document', raw: s, path: d[1], locator: d[2] || null }
  const m = new RegExp(`^${MARKER_SOURCE}$`).exec(s)
  if (!m) return null
  if (m[1] !== undefined) {
    const spec = m[1]
    const slash = spec.lastIndexOf('/')
    return { kind: 'fact', raw: s, key: slash >= 0 ? spec.slice(slash + 1) : spec,
      project: slash >= 0 ? spec.slice(0, slash) : null, alt: m[2] ? Number(m[2]) : null }
  }
  const step = m[5].trim()
  if (m[4]) return { kind: 'change', raw: s, a: m[3], b: m[4], step: step.replace(/%$/, '').trim(), pct: step.endsWith('%') }
  return { kind: 'step', raw: s, trace: m[3], step }
}

/** All markers in a text with their offsets (trace/fact markers and document cites). */
export function findMarkers(text: string): { raw: string; start: number; end: number }[] {
  const re = new RegExp(`${MARKER_SOURCE}|${DOC_CITE_SOURCE}`, 'g')
  const out: { raw: string; start: number; end: number }[] = []
  for (const m of text.matchAll(re)) out.push({ raw: m[0], start: m.index!, end: m.index! + m[0].length })
  return out
}

export function isProjectAssumption(m: Marker | null): boolean {
  return m?.kind === 'fact' && m.project !== null
}

export function traceOf(marker: string): string | null {
  const m = parseMarker(marker)
  return m?.kind === 'step' ? m.trace : m?.kind === 'change' ? m.b : null
}
