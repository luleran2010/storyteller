// Records mock API fixtures from a running Storyteller API (plan 8: mock API with fixtures from the corpus).
//   uv run storyteller serve            (in the repository root)
//   node scripts/record-fixtures.mjs    (in web/)
// Each GET response is stored in mock/fixtures/<key>.json; the request list grows with the phases.
// Requests derived from earlier responses (first trace, first document, ...) are added by `derive`.
import { mkdirSync, writeFileSync, readdirSync, unlinkSync } from 'node:fs'
import { createHash } from 'node:crypto'

const BASE = process.env.API ?? 'http://127.0.0.1:8000'
const OUT = new URL('../mock/fixtures/', import.meta.url)
mkdirSync(OUT, { recursive: true })

// same function as fixtureName() in mock/plugin.ts
function fixtureName(pathWithQuery) {
  const hash = createHash('sha1').update(pathWithQuery).digest('hex').slice(0, 8)
  return pathWithQuery.replace(/^\/api\//, '').replace(/[^A-Za-z0-9._-]+/g, '_').slice(0, 80) + '-' + hash + '.json'
}

let cookie = ''
async function call(method, path, body) {
  const res = await fetch(BASE + path, {
    method, headers: { 'content-type': 'application/json', cookie }, body: body ? JSON.stringify(body) : undefined,
  })
  const set = res.headers.get('set-cookie')
  if (set) cookie = set.split(';')[0]
  const type = res.headers.get('content-type') ?? ''
  return { status: res.status, body: type.includes('json') ? await res.json() : await res.text() }
}

const recorded = new Set()
async function record(path) {
  if (recorded.has(path)) return null
  recorded.add(path)
  const r = await call('GET', path)
  if (r.status !== 200) { console.warn(`skip ${path}: ${r.status}`); return null }
  const name = fixtureName(path)
  writeFileSync(new URL(name, OUT), typeof r.body === 'string' ? JSON.stringify({ __html: r.body }) : JSON.stringify(r.body, null, 1))
  return r.body
}

for (const f of readdirSync(OUT)) if (f.endsWith('.json')) unlinkSync(new URL(f, OUT))

const users = await call('GET', '/api/auth/users')
writeFileSync(new URL('auth_users.json', OUT), JSON.stringify(users.body, null, 1))
await call('POST', '/api/auth/login', { user: 'anna', password: 'demo' })

const STATIC = [
  '/api/profile', '/api/projects', '/api/overview', '/api/claims', '/api/models',
  '/api/documents', '/api/facts', '/api/calcs', '/api/issues', '/api/narratives', '/api/entities', '/api/narrative-templates',
]
const projects = await record('/api/projects')
for (const p of STATIC) await record(p)
for (const p of projects ?? []) {
  for (const path of [`/api/projects/${p.id}`, `/api/projects/${p.id}/members`, `/api/documents?project=${p.id}`,
    `/api/calcs?project=${p.id}`, `/api/issues?project=${p.id}`, `/api/narratives?project=${p.id}`, `/api/facts?project=${p.id}`,
    `/api/overview?project=${p.id}`]) await record(path)
}

// evidence for every marker in the recorded chat streams (mock/streams/*.sse)
const { readFileSync } = await import('node:fs')
const streams = new URL('../mock/streams/', import.meta.url)
let streamFiles = []
try { streamFiles = readdirSync(streams).filter(f => f.endsWith('.sse')) } catch { /* none yet */ }
const markers = new Set()
for (const f of streamFiles) {
  const text = readFileSync(new URL(f, streams), 'utf8')
  for (const m of text.matchAll(/\{\{[^{}]+\}\}|\[[^\[\]\n#;"]+?\.[A-Za-z0-9]{2,5}(?:#[^\[\]\n"]*)?\]/g)) {
    if (!/^\{\{\s*F\d+\s*\}\}$/.test(m[0])) markers.add(m[0])
  }
}
// narratives: details and every marker they cite or plan with (mock/narratives/planned.json too)
const shallow = new Set()   // narrative markers: the value and its documents, not the whole calculation tree
const narrativeList = (await call('GET', '/api/narratives')).body
for (const n of narrativeList) {
  const d = await record(`/api/narratives/${n.id}`)
  for (const m of (d?.text ?? '').match(/\{\{[^{}]+\}\}/g) ?? []) shallow.add(m)
}
try {
  const planned = JSON.parse(readFileSync(new URL('../mock/narratives/planned.json', import.meta.url), 'utf8'))
  for (const m of planned.book ?? []) shallow.add(m)
  const draft = readFileSync(new URL('../mock/streams/narrative-draft.sse.txt', import.meta.url), 'utf8')
  for (const m of draft.matchAll(/\{\{[^{}]+\}\}/g)) markers.add(m[0])
} catch { /* no recorded narrative */ }
// (sentence-flag evidence is answered by the mock from its in-memory turns, so flags are not recorded here)
const extra = (process.env.MARKERS ?? '').split('\n').filter(Boolean)
// walk the evidence panel's links: depends-on steps down to the inputs, and each evidence document location
async function evidence(m, depth, maxDepth = 6) {
  const body = await record(`/api/evidence?marker=${encodeURIComponent(m)}`)
  if (!body || recorded.size > 600) return
  for (const e of [...(body.step?.evidence ?? []), ...(body.fact?.evidence ?? [])]) {
    await record(`/api/evidence?marker=${encodeURIComponent(`[${e.source}${e.locator ? `#${e.locator}` : ''}]`)}`)
  }
  for (const s of body.sources ?? []) await record(`/api/evidence?marker=${encodeURIComponent(`[${s}]`)}`)
  if (depth < maxDepth) for (const d of body.step?.depends_on ?? []) await evidence(d.marker, depth + 1, maxDepth)
}
for (const m of [...markers, ...extra]) await evidence(m, 0)
for (const m of shallow) await evidence(m, 0, 1)

// F2: trace lists per module and status, document details for every cited or project document
const profile = (await call('GET', '/api/profile')).body
for (const m of Object.keys(profile.calc_modules)) await record(`/api/calcs?module=${m}`)
for (const s of ['stale', 'current']) await record(`/api/calcs?status=${s}`)
await record('/api/calcs?scenario=what_if')
for (const p of projects ?? []) await record(`/api/projects/${p.id}/members?kind=document`)
const docIds = new Set()
for (const f of readdirSync(OUT)) {
  if (!f.startsWith('evidence_')) continue
  const body = JSON.parse(readFileSync(new URL(f, OUT), 'utf8'))
  if (body.kind === 'document') docIds.add(body.id)
  for (const s of body.sources ?? []) docIds.add(s)
}
for (const p of projects ?? []) for (const d of (await call('GET', `/api/documents?project=${p.id}`)).body) docIds.add(d.id)
for (const d of (await call('GET', '/api/documents?status=superseded')).body.slice(0, 3)) docIds.add(d.id)
await record('/api/documents?status=superseded')
for (const id of docIds) await record(`/api/documents/${id}`)

// F3: issues (open and resolved) with details and the facts they are about, the audit log
for (const s of ['open', 'resolved']) {
  for (const i of (await record(`/api/issues?status=${s}`)) ?? []) {
    await record(`/api/issues/${encodeURIComponent(i.id)}`)
    if (i.fact_key && !i.fact_key.startsWith('claim.')) {
      await record(`/api/facts/${i.fact_key}`)
      if (i.project_id) await record(`/api/facts/${i.fact_key}?project=${i.project_id}`)
    }
  }
}
for (const p of projects ?? []) for (const s of ['open']) await record(`/api/issues?status=${s}&project=${p.id}`)
await record('/api/audit')
// F5: company values of every attribute that allows a project assumption (the Assumptions tab)
for (const k of profile.assumption_keys ?? []) await record(`/api/facts/${k}`)

const calcs = (await call('GET', '/api/calcs')).body
const overview = (await call('GET', '/api/overview')).body
const wanted = new Set([...overview.cards.map(c => c.trace_id), ...calcs.slice(0, 12).map(c => c.trace_id)])
for (const c of calcs.filter(c => wanted.has(c.trace_id))) {
  // the Graph tab shows the HTML graph in a frame; it is stored as { __html } and served as text/html
  for (const p of [`/api/calcs/${c.trace_id}`, `/api/calcs/${c.trace_id}/explain`, `/api/calcs/${c.trace_id}/graph`]) await record(p)
  // compare with the first few other traces of the same module (the Compare tab's choices)
  for (const o of calcs.filter(o => o.module === c.module && o.trace_id !== c.trace_id).slice(0, 3)) {
    await record(`/api/calcs/compare?a=${encodeURIComponent(o.trace_id)}&b=${encodeURIComponent(c.trace_id)}`)
  }
}
await recordChecks(call, OUT)
console.log(`recorded ${recorded.size} fixtures into mock/fixtures/`)

// Input checks (POST /api/calc/check) for the Run dialog, keyed by module, parameters and scope: one with a missing
// required input (a vessel without a voyage report) and one with a missing optional input (an engine without a methane
// slip). The mock answers a check with the entry whose parameters it matches; open requests are added in memory.
export async function recordChecks(callApi, out) {
  const CHECKS = [
    { module: 'fueleu_vessel', params: { vessel: 'V03', slip_source: 'annex_ii', year: 2025 }, project: null },
    { module: 'cat11_use_phase', params: { product: 'W-46F', segment: 'container', scenario: 'baseline', units: 1, methodology: 'v3' }, project: null },
  ]
  const checks = []
  for (const c of CHECKS) {
    const r = await callApi('POST', '/api/calc/check', c)
    for (const i of r.body?.inputs ?? []) i.requests = []      // open requests come from the mock's memory
    if (r.status === 200) checks.push({ request: c, response: r.body })
    else console.warn(`skip check ${c.module}: ${r.status}`)
  }
  writeFileSync(new URL('calc_check.json', out), JSON.stringify(checks, null, 1))
}
