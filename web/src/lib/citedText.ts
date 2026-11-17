// CitedText rendering (plan 4.2). Input: the marker text the backend checked (chat `done.text`, narrative drafts),
// its citation report and its consistency report. All offsets in both reports are character offsets into that
// raw text, so the text is never edited before the offsets are applied:
//
//   1. every cited number (with its unit) becomes a chip token; markers are hidden; document cites become a small
//      document chip; numbers no marker covers become greyed "unverified" tokens;
//   2. flagged sentences get open/close tokens (zero width);
//   3. the tokenised text is rendered as Markdown and sanitised (DOMPurify);
//   4. tokens are replaced by DOM nodes built with textContent (never HTML strings from the API).
//
// While a chat answer streams there is no report yet: `{{F3}}` references become chips once the `facts` event has
// resolved them, and a placeholder chip before that.
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import type { Citation, CitationReport, ConsistencyReport, FactRef, Flag } from '@/api/types'
import { FACT_REF_SOURCE, findMarkers, parseMarker } from './markers'
import { basename, formatNumber } from './format'

const md = new MarkdownIt({ html: false, linkify: false, breaks: false })

export type ChipStatus =
  | 'current' | 'assumption' | 'project_assumption' | 'what_if' | 'stale' | 'superseded' | 'expired'
  | 'unverified' | 'mismatch' | 'document' | 'pending'

export interface Chip {
  kind: 'value' | 'document' | 'uncited' | 'ref'
  text: string
  status: ChipStatus
  marker: string | null
  label?: string
  qualifiers?: Record<string, string>
  message?: string | null
  value?: string
  unit?: string
}

export interface FlagGroup { ids: string[]; flags: Flag[]; overridden: boolean }

export interface CitedInput {
  text: string
  citations?: CitationReport | null
  consistency?: ConsistencyReport | null
  facts?: Record<string, FactRef> | null     // streaming {{Fn}} references
  staleTraces?: Set<string>                   // trace ids whose status is stale
}

export interface CitedOutput { html: string; chips: Chip[]; flags: FlagGroup[] }

// private-use characters: never in API text, kept as plain text by markdown-it and DOMPurify
const TOK = ''            // chip:        <n> 
const TOK_END = ''
const FLAG_OPEN = ''      // flag open:   <n> 
const FLAG_OPEN_END = ''
const FLAG_CLOSE = ''

interface Edit { start: number; end: number; insert: string; order: number }

/** Inline labels for chips whose status is not colour alone (plan 4.2: what-if and project assumption). */
export const CHIP_LABEL: Partial<Record<ChipStatus, string>> = {
  project_assumption: 'project assumption', what_if: 'what-if', assumption: 'assumption', stale: 'stale',
  superseded: 'superseded', expired: 'expired', mismatch: 'mismatch',
}

export function chipStatus(c: Citation, stale?: Set<string>): ChipStatus {
  if (c.status === 'document') return 'document'
  if (c.status === 'mismatch') return 'mismatch'
  if (c.status === 'unknown' || c.status === 'invalid' || !c.resolved) return 'unverified'
  return resolvedStatus(c.marker, c.resolved.qualifiers, c.resolved.status, stale)
}

export function resolvedStatus(marker: string, qualifiers: Record<string, string> | undefined, status: string | undefined,
  stale?: Set<string>): ChipStatus {
  const m = parseMarker(marker)
  if (m?.kind === 'fact' && m.project) return 'project_assumption'
  const basis = qualifiers?.basis ?? ''
  if (basis.includes('what_if')) return 'what_if'
  if (status === 'superseded' || status === 'expired') return status
  const trace = m?.kind === 'step' ? m.trace : m?.kind === 'change' ? m.b : null
  if (trace && stale?.has(trace)) return 'stale'
  if (m?.kind === 'change' && stale?.has(m.a)) return 'stale'
  if (basis === 'assumption' || basis === 'estimated') return 'assumption'
  return 'current'
}

/**
 * Where the written number really starts. Answers checked before the fix in `chat/citations.py` can carry a
 * `written_start` that includes one leading space, and stored narrative citations have no offsets at all, so the
 * number is located at or just after the reported offset; failing that, the nearest occurrence before the marker.
 */
export function alignWritten(text: string, written: string, start: number | null | undefined, markerStart: number): number | null {
  if (start !== null && start !== undefined) {
    for (const d of [0, 1, 2, -1]) if (text.startsWith(written, start + d)) return start + d
  }
  const i = text.lastIndexOf(written, markerStart)
  return i >= 0 && markerStart - i < 80 ? i : null
}

/** Extend a cited number over its unit: "18,594 tCO2e {{m}}" -> chip "18,594 tCO2e". */
function chipEnd(text: string, numEnd: number, markerStart: number): number {
  if (markerStart < numEnd) return numEnd
  const gap = text.slice(numEnd, markerStart)
  const unit = gap.trim()
  // a unit such as "tCO2e", "g/kWh" or "%" - not prose, punctuation or another number
  if (gap.length <= 24 && unit && !/[\n;:,()\[\]{}*]|\.\s|\.$|(^|\s)[-+−]?\d/.test(unit) && unit.split(/\s+/).length <= 2) {
    return numEnd + gap.trimEnd().length
  }
  return numEnd
}

/** Move a flag's start past Markdown block syntax at the start of its line (bullets, numbers, headings). */
function flagStart(text: string, start: number): number {
  const lineStart = text.lastIndexOf('\n', start - 1) + 1
  if (text.slice(lineStart, start).trim()) return start
  const m = /^\s*(?:[-*+]\s+|\d+[.)]\s+|#{1,6}\s+|>\s*)/.exec(text.slice(start))
  return m ? start + m[0].length : start
}

export function buildCited(input: CitedInput): CitedOutput {
  const { text } = input
  const chips: Chip[] = []
  const edits: Edit[] = []
  const covered: [number, number][] = []
  const addChip = (start: number, end: number, chip: Chip, order = 1) => {
    chips.push(chip)
    edits.push({ start, end, insert: `${TOK}${chips.length - 1}${TOK_END}`, order })
    covered.push([start, end])
  }
  const isCovered = (s: number, e: number) => covered.some(([a, b]) => s < b && e > a)

  // 1a. citations from the report
  const seenMarkerSpans = new Set<string>()
  for (const c of input.citations?.citations ?? []) {
    const span = `${c.start}:${c.end}`
    const status = chipStatus(c, input.staleTraces)
    const ws = c.written ? alignWritten(text, c.written, c.written_start, c.start) : null
    if (c.written && ws !== null) {
      const end = chipEnd(text, ws + c.written.length, c.start)
      if (!isCovered(ws, end)) {
        addChip(ws, end, {
          kind: 'value', text: text.slice(ws, end), status, marker: c.marker,
          label: c.resolved?.label, qualifiers: c.resolved?.qualifiers, message: c.message,
          value: c.resolved?.value, unit: c.resolved?.unit,
        })
      }
    }
    if (!seenMarkerSpans.has(span)) {
      seenMarkerSpans.add(span)
      if (c.status === 'document') {
        const m = parseMarker(c.marker)
        const name = m?.kind === 'document' ? basename(m.path) : c.marker
        addChip(c.start, c.end, { kind: 'document', text: name, status: 'document', marker: c.marker,
          label: m?.kind === 'document' ? m.path : undefined, qualifiers: m?.kind === 'document' && m.locator ? { location: m.locator } : undefined })
      } else if (!c.written) {
        // a marker with no number before it: a plain reference
        addChip(c.start, c.end, { kind: 'ref', text: c.resolved ? formatRef(c.resolved.value, c.resolved.unit) : 'source',
          status, marker: c.marker, label: c.resolved?.label, qualifiers: c.resolved?.qualifiers, message: c.message })
      } else {
        edits.push({ start: c.start, end: c.end, insert: '', order: 1 })
        covered.push([c.start, c.end])
      }
    }
  }

  // 1b. numbers no marker covers: greyed, "not verified against a source" (plan 3.6)
  for (const u of input.citations?.uncited ?? []) {
    if (!isCovered(u.start, u.end)) addChip(u.start, u.end, { kind: 'uncited', text: u.text, status: 'unverified', marker: null })
  }

  // 1c. streaming fact references {{F3}}
  for (const m of text.matchAll(new RegExp(FACT_REF_SOURCE, 'g'))) {
    const s = m.index!, e = s + m[0].length
    if (isCovered(s, e)) continue
    const f = input.facts?.[m[1]]
    addChip(s, e, f
      ? { kind: 'value', text: f.display, status: resolvedStatus(f.marker, undefined, undefined, input.staleTraces),
          marker: f.marker, label: f.label, unit: f.unit }
      : { kind: 'value', text: '…', status: 'pending', marker: null, label: `${m[1]} (resolving)` })
  }

  // 1d. markers the report does not list (text without a report): never shown as raw text
  for (const m of findMarkers(text)) {
    if (isCovered(m.start, m.end)) continue
    const p = parseMarker(m.raw)
    if (p?.kind === 'document') {
      addChip(m.start, m.end, { kind: 'document', text: basename(p.path), status: 'document', marker: m.raw, label: p.path })
    } else {
      addChip(m.start, m.end, { kind: 'ref', text: 'source', status: 'unverified', marker: m.raw })
    }
  }

  // 2. sentence flags, grouped by span (one sentence can fail several checks)
  const groups = new Map<string, FlagGroup & { start: number; end: number }>()
  for (const f of input.consistency?.flags ?? []) {
    const k = `${f.start}:${f.end}`
    const g = groups.get(k) ?? { ids: [], flags: [], overridden: true, start: f.start, end: f.end }
    g.ids.push(f.id); g.flags.push(f); g.overridden = g.overridden && !!f.override
    groups.set(k, g)
  }
  const flagGroups = [...groups.values()]
  flagGroups.forEach((g, i) => {
    edits.push({ start: flagStart(text, g.start), end: flagStart(text, g.start), insert: `${FLAG_OPEN}${i}${FLAG_OPEN_END}`, order: 0 })
    edits.push({ start: g.end, end: g.end, insert: FLAG_CLOSE, order: 2 })
  })

  // apply edits from the end so earlier offsets stay valid; at one position: close (2), chip (1), open (0)
  edits.sort((a, b) => b.start - a.start || b.order - a.order)
  let out = text
  let limit = text.length + 1
  for (const e of edits) {
    if (e.end > limit && e.start !== e.end) continue   // overlapping replacement (should not happen): skip
    out = out.slice(0, e.start) + e.insert + out.slice(e.end)
    if (e.start !== e.end) limit = e.start
  }

  const html = DOMPurify.sanitize(md.render(out))
  return { html: inject(html, chips, flagGroups), chips, flags: flagGroups.map(({ ids, flags, overridden }) => ({ ids, flags, overridden })) }
}

function formatRef(value: string, unit: string) {
  const v = formatNumber(value)
  return unit && unit !== '-' ? `${v} ${unit}` : v
}

const ICON_FLAG = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" y1="22" x2="4" y2="15"/></svg>'
const ICON_HELP = '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>'
const ICON_DOC = '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>'

/** Replace the tokens in sanitised HTML with chip and flag nodes (built with textContent, so nothing is injected). */
function inject(html: string, chips: Chip[], flags: FlagGroup[]): string {
  const tpl = document.createElement('template')
  tpl.innerHTML = html
  const walker = document.createTreeWalker(tpl.content, NodeFilter.SHOW_TEXT)
  const nodes: Text[] = []
  while (walker.nextNode()) nodes.push(walker.currentNode as Text)
  const re = /(\d+)|(\d+)|/g
  let open: number | null = null           // flag group open across text nodes

  const wrapFlag = (node: Node, g: number): Node => {
    const span = document.createElement('span')
    span.className = flags[g].overridden ? 'flagged overridden' : 'flagged'
    span.dataset.flag = String(g)
    span.appendChild(node)
    return span
  }

  for (const node of nodes) {
    const s = node.data
    if (!re.test(s) && open === null) continue
    re.lastIndex = 0
    const frag = document.createDocumentFragment()
    let last = 0
    const pushText = (t: string) => {
      if (!t) return
      const tn = document.createTextNode(t)
      frag.appendChild(open !== null ? wrapFlag(tn, open) : tn)
    }
    for (const m of s.matchAll(re)) {
      pushText(s.slice(last, m.index))
      last = m.index! + m[0].length
      if (m[1] !== undefined) {
        const el = chipNode(chips[Number(m[1])], Number(m[1]))
        frag.appendChild(open !== null ? wrapFlag(el, open) : el)
      } else if (m[2] !== undefined) {
        open = Number(m[2])
      } else if (open !== null) {
        frag.appendChild(flagButton(open, flags[open]))
        open = null
      }
    }
    pushText(s.slice(last))
    node.replaceWith(frag)
  }
  return tpl.innerHTML
}

function chipNode(chip: Chip, idx: number): HTMLElement {
  const interactive = chip.marker !== null
  const el = document.createElement(interactive ? 'button' : 'span')
  if (interactive) (el as HTMLButtonElement).type = 'button'
  el.className = `cite cite-${chip.kind} st-${chip.status}`
  el.dataset.chip = String(idx)
  if (chip.marker) el.dataset.marker = chip.marker
  if (chip.kind === 'uncited') el.innerHTML = ICON_HELP
  if (chip.kind === 'document') el.innerHTML = ICON_DOC
  el.appendChild(document.createTextNode(chip.text))
  const label = CHIP_LABEL[chip.status]
  if (label && chip.kind !== 'document') {
    const l = document.createElement('span')
    l.className = 'cite-label'
    l.textContent = `· ${label}`
    el.appendChild(l)
  }
  if (chip.kind === 'uncited') el.setAttribute('aria-label', `${chip.text} (not verified against a source)`)
  return el
}

function flagButton(g: number, group: FlagGroup): HTMLElement {
  const b = document.createElement('button')
  b.type = 'button'
  b.className = group.overridden ? 'flag-btn overridden' : 'flag-btn'
  b.dataset.flag = String(g)
  b.setAttribute('aria-label', `Sentence flag: ${group.flags.map(f => f.message).join('; ')}`)
  b.innerHTML = ICON_FLAG
  return b
}
