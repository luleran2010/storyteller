// Stored narrative citations carry no offsets (writer/narrative.py keeps marker, status, written number, label,
// sources and qualifiers). CitedText needs a CitationReport with offsets, so each marker is located in the text in
// order and its written number is found right before it. The consistency report's offsets already point into the
// same text.
import type { Citation, CitationReport, NarrativeCitation } from '@/api/types'
import { findMarkers } from './markers'
import { alignWritten } from './citedText'

export function narrativeReport(text: string, stored: NarrativeCitation[] | null | undefined): CitationReport {
  const queue = new Map<string, NarrativeCitation[]>()
  for (const c of stored ?? []) queue.set(c.marker, [...(queue.get(c.marker) ?? []), c])
  const citations: Citation[] = []
  let prevEnd = 0
  for (const m of findMarkers(text)) {
    const list = queue.get(m.raw)
    const c = list?.shift() ?? null
    const written = c?.written ?? null
    const ws = written ? alignWritten(text, written, null, m.start) : null
    citations.push({
      marker: m.raw, start: m.start, end: m.end,
      status: (c?.status ?? (m.raw.startsWith('[') ? 'document' : 'unknown')) as Citation['status'],
      written: ws !== null && ws >= prevEnd ? written : null,
      written_start: ws !== null && ws >= prevEnd ? ws : null,
      resolved: c && c.status !== 'document' ? {
        marker: m.raw, kind: m.raw.includes('fact:') ? 'fact' : 'trace', value: '', unit: '', label: c.label ?? '',
        mode: 'value', qualifiers: c.qualifiers ?? {}, status: 'current', sources: c.sources ?? [], is_change: false, notes: [],
      } : null,
      message: null, auto: false,
    })
    prevEnd = m.end
  }
  return { citations, uncited: [] }
}
