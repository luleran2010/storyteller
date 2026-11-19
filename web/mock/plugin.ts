// Mock API for `vite --mode mock` and the Playwright tests (plan 7, 8): GET requests are answered from fixtures
// recorded from the real API (scripts/record-fixtures.mjs); sessions, conversations and narratives live in memory;
// POST streams replay recorded SSE files from mock/streams/ so tests are deterministic and need no model.
import type { Plugin } from 'vite'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { createHash, randomUUID } from 'node:crypto'
import { fileURLToPath } from 'node:url'

const DIR = fileURLToPath(new URL('.', import.meta.url))
const FIX = `${DIR}fixtures/`
const STREAMS = `${DIR}streams/`

export function fixtureName(pathWithQuery: string): string {
  const hash = createHash('sha1').update(pathWithQuery).digest('hex').slice(0, 8)
  return pathWithQuery.replace(/^\/api\//, '').replace(/[^A-Za-z0-9._-]+/g, '_').slice(0, 80) + '-' + hash + '.json'
}

type Json = Record<string, unknown>
interface Conv { id: string; user: string; title: string | null; project_id: string | null; created_at: string; updated_at: string; turns: Json[] }

const PERMS: Record<string, string[]> = {
  chat: ['analyst', 'head', 'engineer', 'sales', 'auditor'],
  narrative: ['analyst', 'head', 'engineer', 'sales'],
  approve: ['head'],
  override: ['analyst', 'head'],
  project: ['analyst', 'head', 'engineer', 'sales', 'admin'],
  calc: ['analyst', 'head', 'engineer', 'sales'],
  assumption: ['analyst', 'head', 'sales'],
  profile: ['head', 'admin'],
  request: ['analyst', 'head', 'engineer', 'sales'],
}

export function createMockState() {
  return {
    sessions: new Map<string, string>(),
    conversations: new Map<string, Conv>(),
    overrides: [] as Json[],
    /** test hook: delay between replayed events in ms */
    delay: Number(process.env.MOCK_DELAY ?? 25),
    /** review state (F3): stale traces, resolved issues, overrides and audit entries made in this mock session */
    stale: new Set<string>(),
    changes: new Map<string, Json[]>(),                 // stale trace -> the inputs changed in this mock session
    resolved: new Map<string, Json>(),
    audit: [] as Json[],
    narratives: new Map<string, Json>(),
    removedNarratives: new Set<string>(),
    suggestions: new Map<string, Json[]>(),
    docFacts: new Map<string, Json[]>(),
    nextSuggestion: 1,
    claimsAdded: [] as Json[],
    claimSuggestions: new Map<string, Json[]>(),       // doc -> Find claims suggestions
    nextClaimSuggestion: 1,
    claimDecisions: new Map<string, Json>(),
    fresh: new Set<string>(),
    assumptions: new Map<string, Map<string, Json>>(),   // project -> key -> manual project value
    /** data requests made in this mock session, and the values entered manually (they answer requests) */
    requests: [] as Json[],
    nextRequest: 1,
    manualFacts: new Set<string>(),                      // "project|key" ('' for company level)
    projectsAdded: new Map<string, Json>(),              // projects created in this mock session (detail)
    members: new Map<string, Json>(),                    // "project|kind|id" -> manual or excluded membership     // recomputed in this mock session: current even if recorded as stale
  }
}
type MockState = ReturnType<typeof createMockState>
/** outgoing material (profile source_rules claim.*.usage_doc_types): the document page offers Find claims */
const OUTGOING = ['customer_email', 'tender_answer', 'marketing']
/** claim wording the mock's "model" picks up in outgoing material */
const CLAIM_CUES = /zero-emission|significantly reduce|less fuel|highly competitive|ideal choice|lower carbon footprint/i

/** Apply the in-memory review state to a recorded response: stale traces and resolved issues. */
function patch(data: unknown, state: MockState): unknown {
  if (Array.isArray(data)) return data.map(d => patch(d, state))
  if (!data || typeof data !== 'object') return data
  const o = { ...(data as Json) }
  for (const [k, v] of Object.entries(o)) if (v && typeof v === 'object') o[k] = patch(v, state)
  if (typeof o.trace_id === 'string' && typeof o.status === 'string') {
    if (state.stale.has(o.trace_id)) o.status = 'stale'
    else if (state.fresh.has(o.trace_id)) o.status = 'current'
    // a trace detail: the inputs changed in this session (recorded stale traces keep no explanation)
    if ('trace' in o && o.status === 'stale' && state.changes.has(o.trace_id)) o.changed_inputs = state.changes.get(o.trace_id)
  }
  if (typeof o.id === 'string' && 'summary' in o && state.resolved.has(o.id)) Object.assign(o, state.resolved.get(o.id))
  return o
}

function issueDetails(): Json[] {
  return readdirSync(FIX).filter(f => f.startsWith('issues_') && !f.startsWith('issues_status')).map(f => readJson(FIX + f) as Json)
    .filter(d => d && typeof d === 'object' && 'affected_traces' in d)
}

function readJson(file: string): unknown {
  return JSON.parse(readFileSync(file, 'utf8'))
}

function fixture(pathWithQuery: string): unknown | undefined {
  const exact = FIX + fixtureName(pathWithQuery)
  if (existsSync(exact)) return readJson(exact)
  return undefined
}

function send(res: ServerResponse, status: number, body: unknown, type = 'application/json') {
  res.statusCode = status
  res.setHeader('content-type', type)
  res.end(typeof body === 'string' ? body : JSON.stringify(body))
}

function problem(res: ServerResponse, status: number, title: string, detail?: unknown) {
  send(res, status, { type: 'about:blank', title, status, detail }, 'application/problem+json')
}

async function body(req: IncomingMessage): Promise<Json> {
  const chunks: Buffer[] = []
  for await (const c of req) chunks.push(c as Buffer)
  const raw = Buffer.concat(chunks).toString('utf8')
  return raw ? JSON.parse(raw) : {}
}

/** Recorded SSE streams: mock/streams/<name>.sse with an optional <name>.match.txt (one keyword per line). */
function pickStream(message: string): string | null {
  if (!existsSync(STREAMS)) return null
  const files = readdirSync(STREAMS).filter(f => f.endsWith('.sse')).sort()
  const low = message.toLowerCase()
  for (const f of files) {
    const match = STREAMS + f.replace(/\.sse$/, '.match.txt')
    if (existsSync(match) && readFileSync(match, 'utf8').split('\n').map(s => s.trim().toLowerCase())
      .filter(Boolean).some(k => low.includes(k))) return STREAMS + f
  }
  return files.length ? STREAMS + files[0] : null
}

function events(file: string): Json[] {
  return readFileSync(file, 'utf8').replace(/\r\n/g, '\n').split('\n\n')
    .map(b => b.split('\n').filter(l => l.startsWith('data:')).map(l => l.slice(5).trimStart()).join('\n'))
    .filter(Boolean).map(d => JSON.parse(d))
}

const now = () => new Date().toISOString().replace(/\.\d+Z$/, '+00:00')

export function mockHandler(state = createMockState()) {
  const users = (): Json[] => (readJson(FIX + 'auth_users.json') as Json[]).map(u => ({ ...u, password: 'demo' }))

  return async function handle(req: IncomingMessage, res: ServerResponse, next: () => void) {
    const url = new URL(req.url ?? '/', 'http://mock')
    if (!url.pathname.startsWith('/api/')) return next()
    const path = url.pathname
    // canonical query (the recorder writes values with encodeURIComponent; browsers use + for spaces)
    const params = [...url.searchParams].map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&')
    const pq = path + (params ? `?${params}` : '')
    const method = req.method ?? 'GET'
    const token = /st_session=([^;]+)/.exec(req.headers.cookie ?? '')?.[1]
    const user = token ? (users().find(u => u.id === state.sessions.get(token)) as Json | undefined) : undefined
    const allow = (action: string) => {
      if (!PERMS[action].includes(String(user?.role))) { problem(res, 403, 'Not allowed', `role ${user?.role} may not ${action}`); return false }
      return true
    }

    try {
      // -- session ------------------------------------------------------------------------------------------------
      if (path === '/api/auth/users') return send(res, 200, readJson(FIX + 'auth_users.json'))
      if (path === '/api/auth/login' && method === 'POST') {
        const b = await body(req)
        const u = users().find(x => x.id === b.user && x.password === b.password)
        if (!u) return problem(res, 401, 'Not signed in', 'unknown user or wrong password')
        const t = randomUUID()
        state.sessions.set(t, String(u.id))
        res.setHeader('set-cookie', `st_session=${t}; HttpOnly; SameSite=Strict; Path=/`)
        return send(res, 200, { id: u.id, name: u.name, role: u.role, ...(u.person ? { person: u.person } : {}) })
      }
      if (path === '/api/auth/logout') {
        if (token) state.sessions.delete(token)
        res.setHeader('set-cookie', 'st_session=; Max-Age=0; Path=/')
        return send(res, 200, { ok: true })
      }
      if (path === '/api/__mock/state' && method === 'POST') {   // test hook
        const b = await body(req)
        if (typeof b.delay === 'number') state.delay = b.delay
        if (b.reset) { state.conversations.clear(); state.stale.clear(); state.changes.clear(); state.resolved.clear(); state.audit.length = 0; state.narratives.clear(); state.removedNarratives.clear(); state.suggestions.clear(); state.docFacts.clear(); state.nextSuggestion = 1; state.claimsAdded.length = 0; state.claimDecisions.clear(); state.claimSuggestions.clear(); state.nextClaimSuggestion = 1; state.fresh.clear(); state.assumptions.clear(); state.members.clear(); state.requests.length = 0; state.nextRequest = 1; state.manualFacts.clear(); state.projectsAdded.clear() }
        return send(res, 200, { ok: true })
      }
      if (!user) return problem(res, 401, 'Not signed in', 'sign in first')
      if (path === '/api/me') return send(res, 200, { id: user.id, name: user.name, role: user.role, ...(user.person ? { person: user.person } : {}) })

      // -- chat -----------------------------------------------------------------------------------------------------
      if (path === '/api/conversations' && method === 'GET') {
        const project = url.searchParams.get('project')
        const list = [...state.conversations.values()]
          .filter(c => c.user === user.id && (!project || c.project_id === project))
          .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
          .map(({ turns: _t, ...c }) => c)
        return send(res, 200, list)
      }
      if (path === '/api/conversations' && method === 'POST') {
        if (!allow('chat')) return
        const b = await body(req)
        const c: Conv = { id: randomUUID().slice(0, 12), user: String(user.id), title: (b.title as string) ?? null,
          project_id: (b.project as string) ?? null, created_at: now(), updated_at: now(), turns: [] }
        state.conversations.set(c.id, c)
        return send(res, 200, c)
      }
      const conv = /^\/api\/conversations\/([^/]+)$/.exec(path)
      if (conv) {
        const c = state.conversations.get(conv[1])
        if (!c) return problem(res, 404, 'Not found', `unknown conversation ${conv[1]}`)
        if (method === 'DELETE') { state.conversations.delete(c.id); return send(res, 200, { ok: true }) }
        return send(res, 200, c)
      }
      if (path === '/api/chat' && method === 'POST') {
        if (!allow('chat')) return
        const b = await body(req)
        const c = state.conversations.get(String(b.conversation_id))
        if (!c) return problem(res, 404, 'Not found', 'unknown conversation')
        const file = pickStream(String(b.message))
        if (!file) return problem(res, 404, 'Not found', 'no recorded stream in mock/streams')
        const focus = typeof b.focus === 'string' ? b.focus : null
        if (focus?.startsWith('project:')) c.project_id = focus.slice(8)
        res.statusCode = 200
        res.setHeader('content-type', 'text/event-stream')
        res.setHeader('cache-control', 'no-cache')
        let closed = false
        req.on('close', () => { closed = true })
        const turnId = randomUUID().slice(0, 12)
        let done: Json | null = null
        for (const ev of events(file)) {
          if (closed) return
          const out = ev.type === 'done' ? (done = { ...ev, turn_id: turnId, project: c.project_id }) : ev
          res.write(`data: ${JSON.stringify(out)}\n\n`)
          if (state.delay) await new Promise(r => setTimeout(r, ev.type === 'text' ? state.delay : state.delay * 4))
        }
        c.turns.push({ id: turnId, seq: c.turns.length, user: user.id, message: b.message, focus, created_at: now(), done })
        c.title = c.title ?? String(b.message).slice(0, 60)
        c.updated_at = now()
        return res.end()
      }
      if (path === '/api/chat/feedback') return send(res, 200, { ok: true })
      const marker = url.searchParams.get('marker') ?? ''
      if (path === '/api/evidence' && marker.startsWith('flag:')) {   // flags of in-memory turns
        const [owner, flagId] = marker.slice(5).split('/')
        const nflags = ((state.narratives.get(owner)?.consistency as Json | null)?.flags as Json[] | undefined) ?? []
        const nf = nflags.find(x => x.id === flagId)
        if (nf) return send(res, 200, { kind: 'flag', owner, ...nf })
        for (const c of state.conversations.values()) {
          const turn = c.turns.find(t => t.id === owner)
          const flags = ((turn?.done as Json | null)?.consistency as { flags?: Json[] } | undefined)?.flags ?? []
          const f = flags.find(x => x.id === flagId)
          if (f) return send(res, 200, { kind: 'flag', owner, ...f })
        }
        return problem(res, 404, 'Not found', `unknown flag ${marker}`)
      }

      const audit = (action: string, kind: string, objectId: string, project: unknown, details: Json) =>
        state.audit.unshift({ id: 100000 + state.audit.length, at: now(), actor: user.id, action, object_kind: kind,
          object_id: objectId, project_id: project ?? null, details })
      // -- narratives (F4): in-memory workflow over a recorded plan and draft --------------------------------------
      const NAR = `${DIR}narratives/`
      const flagsOpen = (n: Json) => {
        const over = new Set(((n.overrides as Json[]) ?? []).map(o => o.flag_id))
        return (((n.consistency as Json | null)?.flags as Json[]) ?? []).filter(f => !over.has(f.id) && !f.override)
      }
      const listRow = (n: Json) => ({ id: n.id, request: n.request, audience: n.audience, project_id: n.project_id, status: n.status,
        updated_at: n.updated_at, flags_open: flagsOpen(n).length,
        flags_overridden: ((n.overrides as Json[]) ?? []).length, outdated: false, approved_at: n.approved_at ?? null, approved_by: n.approved_by ?? null,
        template_id: n.template_id ?? null })
      if (path === '/api/narratives' && method === 'GET') {
        const project = url.searchParams.get('project')
        const recorded = ((fixture(pq) as Json[] | undefined) ?? []).filter(r => !state.narratives.has(String(r.id)) && !state.removedNarratives.has(String(r.id)))
        const mine = [...state.narratives.values()].filter(n => !project || n.project_id === project).map(listRow)
        return send(res, 200, [...mine.reverse(), ...recorded])
      }
      if (path === '/api/narratives' && method === 'POST') {
        if (!allow('narrative')) return
        const b = await body(req)
        // the same template rules as NarrativeService.create (narrative_templates.yaml, recorded)
        const tpl = b.template ? ((fixture('/api/narrative-templates') as Json[] | undefined) ?? []).find(x => x.id === b.template) : undefined
        if (b.template && !tpl) return problem(res, 422, 'Unprocessable', `unknown template ${b.template}`)
        const audience = b.audience ?? tpl?.audience ?? 'customer'
        if (tpl && tpl.audience !== audience) return problem(res, 422, 'Unprocessable', `template '${tpl.name}' is for the ${tpl.audience} audience, not ${audience}`)
        if (tpl?.scope === 'company' && b.project) return problem(res, 422, 'Unprocessable', `template '${tpl.name}' is always company level: set the project to none`)
        if (tpl?.scope === 'project' && !b.project) return problem(res, 422, 'Unprocessable', `template '${tpl.name}' needs a project`)
        const entities = b.entities ?? ((tpl?.entities as Json[] | undefined) ?? []).map(e => e.id)
        const n: Json = { id: randomUUID().replace(/-/g, '').slice(0, 12), request: b.request, audience,
          project_id: b.project ?? null, status: 'created', text: null, plan: null, plan_flags: null, book: null, consistency: null,
          citations: null, traces: null, removed: null, overrides: [], comments: [], created_by: user.id, created_at: now(),
          updated_at: now(), approved_by: null, approved_at: null, outdated: [], template_id: tpl?.id ?? null, entities,
          length: b.length ?? tpl?.length ?? 'medium', language: b.language ?? 'en' }
        state.narratives.set(String(n.id), n)
        return send(res, 200, n)
      }
      const del = /^\/api\/narratives\/([^/]+)$/.exec(path)
      if (del && method === 'DELETE') {
        const n = state.narratives.get(del[1]) ?? (fixture(`/api/narratives/${del[1]}`) as Json | undefined)
        if (!n || state.removedNarratives.has(del[1])) return problem(res, 404, 'Not found', del[1])
        if (!allow(n.status === 'approved' ? 'approve' : 'narrative')) return
        const b = await body(req)
        if (!String(b.reason ?? '').trim()) return problem(res, 422, 'Unprocessable', 'a reason is required')
        state.removedNarratives.add(del[1]); state.narratives.delete(del[1])
        audit('narrative.remove', 'narrative', del[1], n.project_id, { reason: b.reason, status: n.status, request: n.request })
        return send(res, 200, { ok: true })
      }
      const nar = /^\/api\/narratives\/([^/]+)(?:\/(plan|draft|comments|submit|request-changes|approve|export))?$/.exec(path)
      if (nar && (state.narratives.has(nar[1]) || method !== 'GET' || nar[2] === 'export')) {
        const n = state.narratives.get(nar[1]) ?? (fixture(`/api/narratives/${nar[1]}`) as Json | undefined)
        if (!n) return problem(res, 404, 'Not found', nar[1])
        state.narratives.set(nar[1], n)
        const action = nar[2]
        if (!action) return send(res, 200, n)
        if (action === 'export') {
          res.statusCode = 200
          res.setHeader('content-type', 'application/pdf')
          res.setHeader('content-disposition', `attachment; filename="narrative_${nar[1]}.pdf"`)
          return res.end(readFileSync(NAR + 'sample.pdf'))
        }
        if (action === 'comments') {
          const b = await body(req)
          ;(n.comments as Json[]).push({ user: user.id, at: now(), text: b.text })
          return send(res, 200, n)
        }
        if (action === 'plan' && method === 'POST') {
          if (!allow('narrative')) return
          const planned = readJson(NAR + 'planned.json') as Json
          Object.assign(n, { status: 'planned', plan: planned.plan, plan_flags: planned.plan_flags, book: planned.book, updated_at: now() })
          return send(res, 200, n)
        }
        if (action === 'plan' && method === 'PUT') {
          if (!allow('narrative')) return
          const b = await body(req)
          const statements = b.statements as Json[]
          const keep = new Set(statements.map(c => c.id))
          Object.assign(n, { status: 'planned', plan: statements,
            plan_flags: ((n.plan_flags as Json[]) ?? []).filter(f => keep.has(f.statement)), updated_at: now() })
          audit('narrative.plan_edit', 'narrative', String(n.id), n.project_id, {})
          return send(res, 200, n)
        }
        if (action === 'draft') {
          if (!allow('narrative')) return
          res.statusCode = 200
          res.setHeader('content-type', 'text/event-stream')
          for (const e of events(NAR.replace('narratives/', 'streams/') + 'narrative-draft.sse.txt')) {
            let out = e
            if (e.type === 'done') {
              const d = e.narrative as Json
              Object.assign(n, { status: 'drafted', text: d.text, consistency: d.consistency, citations: d.citations, traces: d.traces,
                removed: d.removed, overrides: [], updated_at: now() })
              out = { ...e, narrative: n }
            }
            res.write(`data: ${JSON.stringify(out)}\n\n`)
            if (state.delay) await new Promise(r => setTimeout(r, state.delay * 4))
          }
          return res.end()
        }
        // review: submit (writer) -> in_review; request changes (approver, reason) -> changes_requested; approve
        const thread = (kind: string, text: string) => (n.comments as Json[]).push({ user: user.id, at: now(), text, kind })
        if (action === 'submit') {
          if (!allow('narrative')) return
          if (!['drafted', 'changes_requested'].includes(String(n.status))) return problem(res, 409, 'Conflict', n.status === 'in_review' ? 'this narrative is already in review' : 'only a draft can be submitted for review')
          const b = await body(req)
          Object.assign(n, { status: 'in_review', submitted_by: user.id, submitted_at: now(), updated_at: now() })
          thread('submitted', String(b.reason ?? '').trim())
          audit('narrative.submit', 'narrative', String(n.id), n.project_id, { note: b.reason ?? '' })
          return send(res, 200, n)
        }
        if (action === 'request-changes') {
          if (!allow('approve')) return
          if (n.status !== 'in_review') return problem(res, 409, 'Conflict', 'only a narrative in review can be sent back')
          const b = await body(req)
          if (!String(b.reason ?? '').trim()) return problem(res, 422, 'Unprocessable', 'say what should change')
          Object.assign(n, { status: 'changes_requested', updated_at: now() })
          thread('changes_requested', String(b.reason).trim())
          audit('narrative.changes_requested', 'narrative', String(n.id), n.project_id, { reason: b.reason })
          return send(res, 200, n)
        }
        if (action === 'approve') {
          if (!allow('approve')) return
          if (!['in_review', 'approved'].includes(String(n.status))) return problem(res, 409, 'Conflict', 'submit the draft for review before approving it')
          const b = await body(req)
          const given = new Map(((b.consistency_overrides as Json[]) ?? []).filter(o => String(o.reason ?? '').trim())
            .map(o => [o.flag_id, { flag_id: o.flag_id, reason: o.reason, user: user.id, at: now() }]))
          const stored = new Map(((n.overrides as Json[]) ?? []).map(o => [o.flag_id, o]))
          for (const [k, v] of given) stored.set(k, v)
          const flags = (((n.consistency as Json | null)?.flags as Json[]) ?? [])
          const open = flags.filter(f => !stored.has(f.id))
          if (open.length) return problem(res, 409, 'Open sentence flags', { open_flags: open })
          const overrides = [...stored.values()].map(o => ({ ...o, check: flags.find(f => f.id === o.flag_id)?.check ?? null }))
          if (n.status === 'in_review') thread('approved', '')
          Object.assign(n, { status: 'approved', approved_by: user.id, approved_at: now(), overrides, updated_at: now(),
            consistency: { ...(n.consistency as Json), flags: flags.map(f => ({ ...f, override: stored.get(f.id) ?? null })) } })
          audit('narrative.approve', 'narrative', String(n.id), n.project_id, { overrides })
          return send(res, 200, n)
        }
      }

      // -- input check and data requests: recorded checks (mock/fixtures/calc_check.json), requests in memory --------
      if (path === '/api/calc/check' && method === 'POST') {
        const b = await body(req)
        const project = (b.project as string) ?? null
        const given = (b.params as Json) ?? {}
        const recorded = existsSync(FIX + 'calc_check.json') ? readJson(FIX + 'calc_check.json') as { request: Json; response: Json }[] : []
        const hit = recorded.find(c => c.request.module === b.module && (c.request.project ?? null) === project
          && Object.entries(c.request.params as Json).every(([k, v]) => String(given[k] ?? '') === String(v)))
        if (!hit) {
          return send(res, 200, { module: b.module, params: given, project, ready: true, inputs: [],
            param_error: 'the mock API has no recorded input check for these parameters' })
        }
        const inputs = (hit.response.inputs as Json[]).map(i => {
          const manual = state.manualFacts.has(`${project ?? ''}|${i.fact_key}`)
          const open = state.requests.filter(r => r.status === 'open' && r.fact_key === i.fact_key && r.project_id === project)
          return (manual ? { ...i, status: 'found', value: 'manual', count: 1, requests: [] } : { ...i, requests: open }) as Json
        })
        return send(res, 200, { ...hit.response, inputs, ready: inputs.every(i => i.status !== 'missing') })
      }
      if (path === '/api/requests' && method === 'GET') {
        const view = url.searchParams.get('view') ?? 'asked_of'
        const status = url.searchParams.get('status')
        const project = url.searchParams.get('project')
        const rows = state.requests.filter(r => (view !== 'asked_by' || r.requested_by === user.id)
          && (view !== 'asked_of' || (r.recipient_kind === 'user' && r.recipient_id === user.id)
            || (r.recipient_kind === 'entity' && !!user.person && r.recipient_id === user.person))
          && (!status || r.status === status) && (!project || r.project_id === project))
        return send(res, 200, [...rows].sort((a, b) => Number(a.status !== 'open') - Number(b.status !== 'open') || Number(b.id) - Number(a.id)))
      }
      if (path === '/api/requests' && method === 'POST') {
        if (!allow('request')) return
        const b = await body(req)
        const kind = String(b.recipient_kind ?? '')
        const project = (b.project as string) ?? null
        let name = String(b.recipient_name ?? '').trim()
        if (kind === 'user') name = String(users().find(u => u.id === b.recipient_id)?.name ?? '')
        if (kind === 'entity') {
          const e = ((fixture('/api/entities') as Json[] | undefined) ?? []).find(x => x.id === b.recipient_id)
          name = String(e?.name || b.recipient_id || '')
        }
        if (!name) return problem(res, 422, 'Error', 'say who is asked (recipient_name)')
        const rid = kind === 'text' ? null : String(b.recipient_id)
        if (state.requests.some(r => r.status === 'open' && r.fact_key === b.fact_key && r.project_id === project
          && r.recipient_kind === kind && (r.recipient_id ?? r.recipient_name) === (rid ?? name))) {
          return problem(res, 409, 'Conflict', `${name} was already asked for ${b.fact_key}`)
        }
        const label = String(b.fact_key).split('|')[0]
        const checks = existsSync(FIX + 'calc_check.json') ? readJson(FIX + 'calc_check.json') as { response: Json }[] : []
        const known = checks.flatMap(c => c.response.inputs as Json[]).find(i => i.fact_key === b.fact_key)
        const r: Json = { id: state.nextRequest++, fact_key: b.fact_key, label: known?.label ?? label, project_id: project,
          module: b.module ?? null, params: b.params ?? {}, recipient_kind: kind, recipient_id: rid, recipient_name: name,
          message: b.message ?? null, due_date: b.due_date ?? null, status: 'open', requested_by: user.id, created_at: now(),
          closed_at: null, closed_by: null, answer_source: null, cancel_reason: null }
        state.requests.push(r)
        audit('request.create', 'request', String(r.id), project, { fact_key: b.fact_key, recipient: `${kind}:${rid ?? name}` })
        return send(res, 200, r)
      }
      const rc = /^\/api\/requests\/(\d+)\/cancel$/.exec(path)
      if (rc && method === 'POST') {
        const r = state.requests.find(x => x.id === Number(rc[1]))
        if (!r) return problem(res, 404, 'Not found', `unknown request ${rc[1]}`)
        if (r.requested_by !== user.id && !PERMS.override.includes(String(user.role))) {
          return problem(res, 403, 'Not allowed', 'only the person who asked, or an analyst or head, may cancel a request')
        }
        const b = await body(req)
        if (r.status !== 'open') return problem(res, 409, 'Conflict', `request ${r.id} is ${r.status}, not open`)
        if (!String(b.reason ?? '').trim()) return problem(res, 422, 'Error', 'a reason is required')
        Object.assign(r, { status: 'cancelled', closed_at: now(), closed_by: user.id, cancel_reason: String(b.reason).trim() })
        audit('request.cancel', 'request', String(r.id), r.project_id, { reason: b.reason })
        return send(res, 200, r)
      }

      // -- review (F3): overrides, issue resolution, recompute, audit -----------------------------------------------
      const ov = /^\/api\/facts\/(.+)\/override$/.exec(path)
      if (ov && (method === 'POST' || method === 'DELETE')) {
        const b = await body(req)
        const project = (b.project as string) ?? null
        if (!allow(project ? 'assumption' : 'override')) return
        if (!String(b.reason ?? '').trim()) return problem(res, 422, 'Error', 'A manual value needs a reason')
        const key = decodeURIComponent(ov[1])
        let stale: string[]
        if (project) {
          // a project assumption affects project-scope traces only (rule 6); the mock marks all of the project's
          const pa = state.assumptions.get(project) ?? new Map<string, Json>()
          if (method === 'POST') pa.set(key, { value: b.value, unit: b.unit, reason: b.reason, user: user.id, at: now() })
          else if (!pa.delete(key)) return problem(res, 404, 'Not found', `no manual value for ${key}`)
          state.assumptions.set(project, pa)
          stale = ((fixture(`/api/calcs?project=${encodeURIComponent(project)}`) as Json[] | undefined) ?? []).map(t => String(t.trace_id))
        } else {
          stale = issueDetails().filter(d => d.fact_key === key).flatMap(d => (d.affected_traces as Json[]).map(t => String(t.trace_id)))
        }
        const fact = fixture(`/api/facts/${key}`) as Json | undefined
        const sources = ((fact?.evidence as Json[] | undefined) ?? []).map(e => String(e.source))
        const was = { value: String(fact?.value ?? ''), unit: (fact?.unit as string) ?? null, project: null, sources }
        const change = method === 'POST'
          ? { fact_key: key, label: key, what: project ? 'project' : 'value', before: was, before_recorded: true,
              now: { value: String(b.value), unit: (b.unit as string) ?? was.unit, project, sources: ['manual value'] }, step: null, used: true }
          : { fact_key: key, label: key, what: project ? 'project' : 'value', before: null, before_recorded: false, now: was, step: null, used: true }
        for (const s of stale) {
          state.stale.add(s); state.fresh.delete(s)
          state.changes.set(s, [...(state.changes.get(s) ?? []).filter(c => c.fact_key !== key), change])
        }
        audit(method === 'POST' ? (project ? 'project_assumption.set' : 'fact.override') : (project ? 'project_assumption.delete' : 'fact.override_removed'),
          'fact', key, project, { value: b.value, unit: b.unit, reason: b.reason })
        if (method === 'POST') {      // a value for a requested input answers the request (the API's DataRequests.sync)
          state.manualFacts.add(`${project ?? ''}|${key}`)
          for (const r of state.requests.filter(x => x.status === 'open' && x.fact_key === key && x.project_id === project)) {
            Object.assign(r, { status: 'answered', closed_at: now(), closed_by: 'system', answer_source: `manual:${user.id}` })
            audit('request.answered', 'request', String(r.id), project, { fact_key: key, source: `manual:${user.id}` })
          }
        } else state.manualFacts.delete(`${project ?? ''}|${key}`)
        return send(res, 200, { fact: fact ? { ...fact, value: b.value ?? fact.value, rule: 'manual' } : null, stale: [...new Set(stale)] })
      }
      const rs = /^\/api\/issues\/(.+)\/resolve$/.exec(path)
      if (rs && method === 'POST') {
        if (!allow('override')) return
        const b = await body(req)
        if (!String(b.resolution ?? '').trim()) return problem(res, 422, 'Error', 'Resolving an issue needs a resolution text')
        const id = decodeURIComponent(rs[1])
        state.resolved.set(id, { status: 'resolved', resolution: b.resolution, resolved_by: user.id, resolved_at: now() })
        audit('issue.resolve', 'issue', id, null, { resolution: b.resolution })
        return send(res, 200, patch(fixture(`/api/issues/${encodeURIComponent(id)}`), state))
      }
      if (path === '/api/calcs/stale-summary' && method === 'GET') {
        const project = url.searchParams.get('project')
        const all = ((fixture(project ? `/api/calcs?project=${encodeURIComponent(project)}` : '/api/calcs') as Json[] | undefined) ?? [])
          .map(t => patch(t, state) as Json).filter(t => t.status === 'stale')
        const groups = new Map<string, Json>()
        for (const t of all) for (const c of state.changes.get(String(t.trace_id)) ?? []) {
          const k = `${c.fact_key}|${JSON.stringify(c.now)}`
          const g = groups.get(k) ?? { ...c, scope: (c.now as Json | null)?.project ? 'project' : 'company', traces: 0, used: 0 }
          g.traces = Number(g.traces) + 1; g.used = Number(g.used) + 1
          groups.set(k, g)
        }
        const companyKeys = new Set([...groups.values()].filter(g => g.scope === 'company').map(g => g.fact_key))
        const companyStale = project && companyKeys.size ? [...state.changes.entries()]
          .filter(([id, cs]) => !all.some(t => t.trace_id === id) && cs.some(c => companyKeys.has(c.fact_key))).length : 0
        // recorded stale traces carry no explanation in the mock: they are left out of the counts
        return send(res, 200, { stale: all.length, changes: [...groups.values()], unchanged: 0, company_stale: companyStale })
      }
      if (path === '/api/calcs/recompute' && method === 'POST') {
        if (!allow('calc')) return
        const b = await body(req)
        const ids = (b.trace_ids as string[] | undefined)?.length ? (b.trace_ids as string[]) : [...state.stale]
        const done = ids.map(i => { state.stale.delete(i); state.changes.delete(i); state.fresh.add(i); return { old: i, new: i } })
        if (done.length) audit('calc.recompute', 'trace', done.map(d => d.old).join(','), null, { recomputed: done })
        return send(res, 200, { recomputed: done, failed: [] })
      }
      if (path === '/api/audit' || path === '/api/audit/export') {
        const recorded = (fixture('/api/audit') as Json[] | undefined) ?? []
        const p = url.searchParams
        const rows = [...state.audit, ...recorded].filter(e => (!p.get('actor') || e.actor === p.get('actor'))
          && (!p.get('type') || String(e.action).startsWith(p.get('type')!)) && (!p.get('project') || e.project_id === p.get('project')))
        if (path === '/api/audit') return send(res, 200, rows)
        const csv = ['at,actor,action,object_kind,object_id,project_id,reason',
          ...rows.map(e => [e.at, e.actor, e.action, e.object_kind, e.object_id, e.project_id ?? '',
            (e.details as Json).reason ?? (e.details as Json).resolution ?? ''].map(v => `"${String(v).replace(/"/g, '""')}"`).join(','))]
        return send(res, 200, csv.join('\n'), 'text/csv')
      }
      if (path === '/api/issues' && method === 'GET') {
        // recorded per status (and project); type and entity are filtered here, as the API does
        const p = url.searchParams
        const status = p.get('status') ?? 'open'
        const project = p.get('project')
        const key = (s: string) => `/api/issues?status=${s}${project ? `&project=${encodeURIComponent(project)}` : ''}`
        const open = (fixture(key('open')) as Json[] | undefined) ?? []
        const resolved = (fixture(key('resolved')) as Json[] | undefined) ?? (project ? [] : [])
        const list = (status === 'open' ? open.filter(i => !state.resolved.has(String(i.id)))
          : [...resolved, ...open.filter(i => state.resolved.has(String(i.id)))])
          .filter(i => (!p.get('type') || i.type === p.get('type')) && (!p.get('entity') || i.entity_id === p.get('entity')))
        return send(res, 200, patch(list, state))
      }

      // -- projects (F5): assumptions and membership changes on top of the recordings ----------------------------
      const factM = /^\/api\/facts\/(.+)$/.exec(path)
      if (factM && method === 'GET' && url.searchParams.get('project')) {
        const pid = url.searchParams.get('project')!
        const key = decodeURIComponent(factM[1])
        const company = fixture(`/api/facts/${key}`) as Json | undefined
        const pa = state.assumptions.get(pid)?.get(key)
        if (!pa) return company ? send(res, 200, company) : problem(res, 404, 'Not found', `no fact ${key}`)
        return send(res, 200, { key, value: pa.value, unit: pa.unit ?? company?.unit ?? null, rule: 'manual', project: pid,
          qualifiers: { ...((company?.qualifiers as Json) ?? {}), basis: 'project_assumption', project: pid },
          evidence: [{ source: '', locator: null, quote: pa.reason, status: 'current' }],
          alternatives: company ? [{ value: company.value, unit: company.unit, reason: `overridden for project ${pid}: manual entry`,
            evidence: (company.evidence as Json[])[0] }] : [], conflicts: [] })
      }
      // create project: the rules' members from the recorded documents (paths, shared types, main entity; the
      // backend also links documents that mention an entity), the project kept in memory
      const rulesPreview = (b: Json) => {
        const rules = (b.rules as Json | undefined) ?? {}
        const docs = (fixture('/api/documents') as Json[] | undefined) ?? []
        const glob = (g: string) => new RegExp('^' + g.split('**/').map(part => part.split('**').map(x => x.split('*')
          .map(y => y.replace(/[.+?^${}()|[\]\\]/g, '\\$&')).join('[^/]*')).join('.*')).join('(?:.*/)?') + '$')
        const out = new Map<string, Json>()
        for (const d of docs) {
          const id = String(d.id)
          const path = ((rules.paths as string[]) ?? []).find(g => glob(g).test(id))
          if (path) out.set(id, { kind: 'document', id, reason: `path ${path}` })
          else if (((rules.doc_types as string[]) ?? []).includes(String(d.doc_type)) && d.status === 'current') out.set(id, { kind: 'document', id, reason: `shared doc type ${d.doc_type}` })
          else {
            const e = ((rules.entities as Json[]) ?? []).find(x => x.id === d.main_entity)
            if (e) out.set(id, { kind: 'document', id, reason: `entity ${e.id} (main)` })
          }
        }
        return { documents: [...out.values()].sort((x, y) => String(x.id).localeCompare(String(y.id))),
          entities: ((rules.entities as Json[]) ?? []).map(e => ({ kind: 'entity', id: e.id, reason: 'listed entity' })) }
      }
      if (path === '/api/projects/preview' && method === 'POST') return send(res, 200, rulesPreview(await body(req)))
      if (path === '/api/projects' && method === 'POST') {
        if (!allow('project')) return
        const b = await body(req)
        const id = String(b.id ?? '').trim()
        const name = String(b.name ?? '').trim()
        const known = [...((fixture('/api/projects') as Json[] | undefined) ?? []), ...state.projectsAdded.values()]
        if (!/^[A-Za-z][A-Za-z0-9_-]{0,31}$/.test(id)) return problem(res, 422, 'Error', 'the id starts with a letter and has at most 32 letters, digits, \'-\' or \'_\'')
        if (!name) return problem(res, 422, 'Error', 'a project needs a name')
        if (known.some(x => String(x.id).toLowerCase() === id.toLowerCase())) return problem(res, 409, 'Conflict', `there is already a project ${id}`)
        const pv = rulesPreview(b)
        const period = (b.period as Json | undefined) ?? {}
        const detail: Json = { id, name, kind: b.kind || null, status: 'active', period_from: period.from || null, period_to: period.to || null,
          updated_at: now(), counts: { ...(pv.documents.length ? { document: pv.documents.length } : {}), ...(pv.entities.length ? { entity: pv.entities.length } : {}) },
          assumptions: [], definition: { id, name, kind: b.kind || null, aliases: b.aliases ?? [], status: 'active', rules: b.rules ?? {}, assumption_sources: b.assumption_sources ?? [] } }
        state.projectsAdded.set(id, detail)
        for (const m of [...pv.documents, ...pv.entities]) {
          state.members.set(`${id}|${m.kind}|${m.id}`, { project_id: id, object_kind: m.kind, object_id: m.id, origin: 'rule', reason: m.reason, added_by: 'profile', added_at: now() })
        }
        audit('project.create', 'project', id, id, { name, project_kind: b.kind ?? null, members: pv.documents.length + pv.entities.length })
        return send(res, 200, detail)
      }
      if (path === '/api/projects' && method === 'GET') {
        const added = [...state.projectsAdded.values()].map(({ id, name, kind, status, period_from, period_to }) => ({ id, name, kind, status, period_from, period_to }))
        return send(res, 200, [...(((fixture(pq) as Json[] | undefined) ?? [])), ...added])
      }
      const projM = /^\/api\/projects\/([^/]+)$/.exec(path)
      if (projM && method === 'GET' && state.projectsAdded.has(projM[1])) return send(res, 200, state.projectsAdded.get(projM[1]))
      if (projM && method === 'GET') {
        const data = fixture(pq) as Json | undefined
        if (!data) return problem(res, 404, 'Not found', projM[1])
        const keys = [...new Set([...(data.assumptions as string[]), ...(state.assumptions.get(projM[1])?.keys() ?? [])])].sort()
        return send(res, 200, { ...data, assumptions: keys })
      }
      const memAdd = /^\/api\/projects\/([^/]+)\/members$/.exec(path)
      if (memAdd && method === 'POST') {
        if (!allow('project')) return
        const b = await body(req)
        if (!String(b.reason ?? '').trim()) return problem(res, 422, 'Error', 'A manual membership needs a reason')
        state.members.set(`${memAdd[1]}|${b.kind}|${b.object_id}`, { project_id: memAdd[1], object_kind: b.kind, object_id: b.object_id,
          origin: 'manual', reason: b.reason, added_by: user.id, added_at: now() })
        audit('project.member_added', String(b.kind), String(b.object_id), memAdd[1], { reason: b.reason })
        return send(res, 200, { ok: true })
      }
      const memDel = /^\/api\/projects\/([^/]+)\/members\/([^/]+)\/(.+)$/.exec(path)
      if (memDel && method === 'DELETE') {
        if (!allow('project')) return
        const b = await body(req)
        if (!String(b.reason ?? '').trim()) return problem(res, 422, 'Error', 'Removing a member needs a reason')
        const oid = decodeURIComponent(memDel[3])
        state.members.set(`${memDel[1]}|${memDel[2]}|${oid}`, { project_id: memDel[1], object_kind: memDel[2], object_id: oid,
          origin: 'excluded', reason: b.reason, added_by: user.id, added_at: now() })
        audit('project.member_removed', memDel[2], oid, memDel[1], { reason: b.reason })
        return send(res, 200, { ok: true })
      }
      // a project's entities (narrative request): entity members and the main entities of member documents from the
      // recordings, plus segments (they belong to no project); the backend also adds what those entities link to
      const projEnt = /^\/api\/projects\/([^/]+)\/entities$/.exec(path)
      if (projEnt && method === 'GET') {
        const members = (fixture(`/api/projects/${projEnt[1]}/members`) as Json[] | undefined)
        if (!members) return problem(res, 404, 'Not found', `unknown project ${projEnt[1]}`)
        const live = members.filter(m => m.origin !== 'excluded' && m.origin !== 'suggested')
        const ids = new Set(live.filter(m => m.object_kind === 'entity').map(m => String(m.object_id)))
        for (const m of live.filter(m => m.object_kind === 'document')) {
          const main = (fixture(`/api/documents/${m.object_id}`) as Json | undefined)?.main_entity
          if (main) ids.add(String(main))
        }
        for (const e of (fixture('/api/entities') as Json[] | undefined) ?? []) if (e.type === 'segment') ids.add(String(e.id))
        return send(res, 200, [...ids].sort())
      }
      const memList = /^\/api\/projects\/([^/]+)\/members$/.exec(path)
      if (memList && method === 'GET') {
        const base = `/api/projects/${memList[1]}/members`
        const kind = url.searchParams.get('kind')
        const rows = ((fixture(base) as Json[] | undefined) ?? []).filter(m => !kind || m.object_kind === kind)
        const changed = [...state.members.values()].filter(m => m.project_id === memList[1] && (!kind || m.object_kind === kind))
        const keyOf = (m: Json) => `${m.object_kind}|${m.object_id}`
        const over = new Map(changed.map(m => [keyOf(m), m]))
        return send(res, 200, [...rows.filter(m => !over.has(keyOf(m))), ...changed])
      }
      if (path === '/api/documents' && method === 'GET' && url.searchParams.get('project')) {
        const pid = url.searchParams.get('project')!
        const rows = (fixture(pq) as Json[] | undefined) ?? []
        const all = (fixture('/api/documents') as Json[] | undefined) ?? []
        const ch = [...state.members.values()].filter(m => m.project_id === pid && m.object_kind === 'document')
        const out = rows.filter(d => !ch.some(m => m.object_id === d.id && m.origin === 'excluded'))
        for (const m of ch.filter(m => m.origin === 'manual')) if (!out.some(d => d.id === m.object_id)) out.push(all.find(d => d.id === m.object_id) ?? { id: m.object_id })
        return send(res, 200, patch(out, state))
      }
      if (path.startsWith('/api/documents/') && method === 'GET') {
        const data = fixture(pq) as Json | undefined
        if (data) {
          const id = String(data.id)
          const ch = [...state.members.values()].filter(m => m.object_kind === 'document' && m.object_id === id)
          const projects = [...(data.projects as Json[]).filter(p => !ch.some(m => m.project_id === p.project_id)),
            ...ch.map(m => ({ project_id: m.project_id, origin: m.origin, reason: m.reason }))]
          return send(res, 200, { ...data, projects, facts: [...(data.facts as Json[]), ...(state.docFacts.get(id) ?? [])],
            find_claims: OUTGOING.includes(String(data.doc_type)) })
        }
      }

      // -- claim register: recorded claims plus claims proposed here, with decisions on top ------------------------
      if (path === '/api/claims' && method === 'GET') {
        const recorded: Json[] = ((fixture('/api/claims') as Json[] | undefined) ?? []).map(c => ({ source: 'register', ...c }))
        const all = [...recorded, ...state.claimsAdded]
        const uses = [...state.claimSuggestions.values()].flat().filter(s => s.status === 'proposed' || s.status === 'linked')
        return send(res, 200, all.map(c => ({ ...c, ...(state.claimDecisions.get(String(c.id)) ?? {}),
          documents: uses.filter(s => s.claim_id === c.id).map(s => ({ doc_id: s.doc_id, quote: s.quote, locator: s.locator })) })))
      }
      if (path === '/api/claims' && method === 'POST') {
        if (!allow('narrative')) return
        const b = await body(req)
        const text = String(b.text ?? '').trim()
        if (text.length < 8) return problem(res, 422, 'Unprocessable', 'a claim needs a full statement')
        const norm = (x: string) => x.toLowerCase().replace(/[^a-z0-9%]+/g, ' ').trim()
        const recorded = (fixture('/api/claims') as Json[] | undefined) ?? []
        const same = [...recorded, ...state.claimsAdded].find(c => norm(String(c.text)) === norm(text))
        if (same) return send(res, 200, { source: 'register', ...same, ...(state.claimDecisions.get(String(same.id)) ?? {}) })
        const c: Json = { id: `AC${String(state.claimsAdded.length + 1).padStart(2, '0')}`, text, status: 'pending', source: 'manual',
          created_by: user.id, created_at: now(), basis: b.basis ?? null }
        state.claimsAdded.push(c)
        audit('claim.proposed', 'claim', String(c.id), null, { text, reason: b.reason ?? '' })
        return send(res, 200, c)
      }
      const cd = /^\/api\/claims\/([^/]+)\/decision$/.exec(path)
      if (cd && method === 'POST') {
        if (!allow('approve')) return
        const b = await body(req)
        const recorded = (fixture('/api/claims') as Json[] | undefined) ?? []
        const c = [...recorded, ...state.claimsAdded].find(x => x.id === cd[1])
        if (!c) return problem(res, 404, 'Not found', cd[1])
        if (!String(b.reason ?? '').trim()) return problem(res, 422, 'Unprocessable', 'a reason is required')
        const d = { status: b.status, reason: b.reason, decided_by: user.id, decided_at: now() }
        state.claimDecisions.set(cd[1], d)
        audit(`claim.${b.status}`, 'claim', cd[1], null, { text: c.text, reason: b.reason, previous: c.status })
        return send(res, 200, { source: 'register', ...c, ...d })
      }

      // -- claim suggestions (document page "Find claims"): sentences with claim wording stand in for the model -------
      const allClaims = (): Json[] => [...((fixture('/api/claims') as Json[] | undefined) ?? []), ...state.claimsAdded]
        .map(c => ({ ...c, ...(state.claimDecisions.get(String(c.id)) ?? {}) }))
      const claimOut = (s: Json) => {
        const c = allClaims().find(x => x.id === (s.claim_id ?? s.existing))
        return { ...s, claim_text: c?.text ?? null, claim_status: c?.status ?? null }
      }
      if (path === '/api/claim-suggestions' && method === 'GET') {
        return send(res, 200, (state.claimSuggestions.get(url.searchParams.get('doc') ?? '') ?? []).map(claimOut))
      }
      if (path === '/api/claim-suggestions' && method === 'POST') {
        if (!allow('narrative')) return
        const b = await body(req)
        const doc = fixture(`/api/documents/${b.doc_id}`) as Json | undefined
        if (!doc) return problem(res, 404, 'Not found', String(b.doc_id))
        if (!OUTGOING.includes(String(doc.doc_type))) return problem(res, 422, 'Unprocessable', `claims are found in outgoing material only; the profile lists ${OUTGOING.join(', ')} (source_rules claim.*.usage_doc_types)`)
        const prior = state.claimSuggestions.get(String(doc.id)) ?? []
        const decided = prior.filter(s => s.status !== 'open')
        const words = (x: string) => x.toLowerCase().match(/[a-z0-9-]{5,}/g) ?? []
        const found: Json[] = []
        String(doc.text).split('\n').forEach((line, i) => {
          if (line.startsWith('>') || line.startsWith('|')) return
          for (const quote of line.match(/[^.!?]+[.!?]/g) ?? []) {
            const q = quote.trim()
            if (!CLAIM_CUES.test(q) || q.endsWith('?') || [...decided, ...found].some(s => s.quote === q)) continue
            const existing = allClaims().find(c => { const w = words(String(c.text)); return w.length > 1 && w.every(x => q.toLowerCase().includes(x)) })
            found.push({ id: state.nextClaimSuggestion++, doc_id: doc.id, quote: q, claim: existing ? String(existing.text) : q,
              existing: existing?.id ?? null, claim_id: null, locator: `line ${i + 1}`, status: 'open', created_at: now(),
              decided_by: null, decided_at: null, reason: null })
          }
        })
        state.claimSuggestions.set(String(doc.id), [...found, ...decided])
        audit('claim.suggestions_found', 'document', String(doc.id), null, { found: found.length })
        return send(res, 200, [...found, ...decided].map(claimOut))
      }
      const cs = /^\/api\/claim-suggestions\/(\d+)\/(propose|link|reject)$/.exec(path)
      if (cs && method === 'POST') {
        if (!allow('narrative')) return
        const s = [...state.claimSuggestions.values()].flat().find(x => x.id === Number(cs[1]))
        if (!s) return problem(res, 404, 'Not found', cs[1])
        if (s.status !== 'open') return problem(res, 409, 'Conflict', `this suggestion was already decided (${s.status})`)
        const b = await body(req)
        const reason = String(b.reason ?? '').trim()
        if (cs[2] !== 'reject' && !reason) return problem(res, 422, 'Unprocessable', 'a reason is required')
        let status = 'rejected'
        let claimId: unknown = null
        if (cs[2] === 'link') {
          if (!s.existing) return problem(res, 422, 'Unprocessable', 'the model matched no registered claim: propose it as a new claim instead')
          status = 'linked'; claimId = s.existing
          audit('claim.use_confirmed', 'claim', String(s.existing), null, { document: s.doc_id, quote: s.quote, reason })
        } else if (cs[2] === 'propose') {
          const norm = (x: string) => x.toLowerCase().replace(/[^a-z0-9%]+/g, ' ').trim()
          const same = allClaims().find(c => norm(String(c.text)) === norm(String(s.claim)))
          if (same) { status = 'linked'; claimId = same.id }
          else {
            const c: Json = { id: `AC${String(state.claimsAdded.length + 1).padStart(2, '0')}`, text: s.claim, status: 'pending', source: 'document',
              source_id: s.doc_id, sentence: s.quote, created_by: user.id, created_at: now(), basis: null }
            state.claimsAdded.push(c)
            audit('claim.proposed', 'claim', String(c.id), null, { text: s.claim, source: 'document', source_id: s.doc_id, reason })
            status = 'proposed'; claimId = c.id
          }
        } else audit('claim.suggestion_rejected', 'document', String(s.doc_id), null, { quote: s.quote, reason })
        Object.assign(s, { status, claim_id: claimId, decided_by: user.id, decided_at: now(), reason })
        return send(res, 200, claimOut(s))
      }

      // -- fact suggestions (document page "Find facts"): table rows of the recorded text stand in for the model ----
      if (path === '/api/fact-suggestions' && method === 'GET') {
        return send(res, 200, state.suggestions.get(url.searchParams.get('doc') ?? '') ?? [])
      }
      if (path === '/api/fact-suggestions' && method === 'POST') {
        if (!allow('override')) return
        const b = await body(req)
        const doc = fixture(`/api/documents/${b.doc_id}`) as Json | undefined
        if (!doc) return problem(res, 404, 'Not found', String(b.doc_id))
        const facts = [...(doc.facts as Json[]), ...(state.docFacts.get(String(doc.id)) ?? [])]
        const prefix = facts.map(f => String(f.key).split('.').slice(0, 2).join('.'))[0]
        if (!prefix) return problem(res, 422, 'Unprocessable', 'the document names no product, supplier, facility, vessel or customer to attach facts to')
        const prior = state.suggestions.get(String(doc.id)) ?? []
        const decided = prior.filter(s => s.status !== 'open')
        const lines = String(doc.text).split('\n')
        const found: Json[] = []
        let heading = ''
        lines.forEach((line, i) => {
          if (line.startsWith('#')) heading = line.replace(/^#+\s*/, '')
          const m = /^\|\s*([^|]+?)\s*\|\s*([\d,]+(?:\.\d+)?)\s*(%|[a-zA-Z/]+)?\s*\|$/.exec(line)
          if (!m) return
          const value = m[2].replace(/,/g, '')
          const key = `${prefix}.${m[1].toLowerCase().replace(/\(.*?\)/g, '').trim().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '')}`
          if (facts.some(f => String(f.value) === value) || [...decided, ...found].some(s => s.key === key && s.value === value)) return
          found.push({ id: state.nextSuggestion++, doc_id: doc.id, key, entity_id: prefix.split('.')[1], label: m[1].toLowerCase(), value,
            unit: m[3] ?? null, quote: line, locator: heading ? `${heading}, line ${i + 1}` : `line ${i + 1}`, status: 'open',
            created_at: now(), decided_by: null, decided_at: null, reason: null })
        })
        state.suggestions.set(String(doc.id), [...found, ...decided])
        audit('fact.suggestions_found', 'document', String(doc.id), null, { found: found.length })
        return send(res, 200, state.suggestions.get(String(doc.id)))
      }
      const fs = /^\/api\/fact-suggestions\/(\d+)\/(accept|rule|reject)$/.exec(path)
      if (fs && method === 'POST') {
        const decision = fs[2]
        if (!allow(decision === 'rule' ? 'profile' : 'override')) return
        const s = [...state.suggestions.values()].flat().find(x => x.id === Number(fs[1]))
        if (!s) return problem(res, 404, 'Not found', fs[1])
        if (s.status !== 'open') return problem(res, 409, 'Conflict', `this suggestion was already decided (${s.status})`)
        const b = await body(req)
        if (decision !== 'reject' && !String(b.reason ?? '').trim()) return problem(res, 422, 'Unprocessable', 'a reason is required')
        Object.assign(s, { status: decision === 'accept' ? 'accepted' : decision === 'rule' ? 'rule' : 'rejected', decided_by: user.id, decided_at: now(), reason: b.reason ?? '' })
        if (decision !== 'reject') {
          const list = state.docFacts.get(String(s.doc_id)) ?? []
          list.push({ key: s.key, value: s.value, unit: s.unit, locator: s.locator })
          state.docFacts.set(String(s.doc_id), list)
        }
        audit(decision === 'accept' ? 'fact.suggestion_accepted' : decision === 'rule' ? 'fact.rule_added' : 'fact.suggestion_rejected',
          decision === 'rule' ? 'document_type' : 'fact', String(s.key), null, { value: s.value, document: s.doc_id, reason: b.reason ?? '' })
        return send(res, 200, { suggestion: s, facts_added: decision === 'reject' ? 0 : 1, stale: [] })
      }

      // -- everything else: recorded fixtures --------------------------------------------------------------------
      if (method === 'GET') {
        const data = fixture(pq)
        // a project created in this mock session has no recordings: its lists are empty
        if (data === undefined && state.projectsAdded.has(url.searchParams.get('project') ?? '')) {
          return path === '/api/overview' ? send(res, 200, { cards: [], open_issues: {}, stale_traces: 0 }) : send(res, 200, [])
        }
        if (data === undefined) return problem(res, 404, 'Not found', `no fixture for ${pq}`)
        if (data && typeof data === 'object' && '__html' in (data as Json)) return send(res, 200, (data as Json).__html, 'text/html')
        if (path === '/api/overview') return send(res, 200, { ...(data as Json), stale_traces: Number((data as Json).stale_traces) + state.stale.size })
        return send(res, 200, patch(data, state))
      }
      return problem(res, 501, 'Not implemented in the mock API', `${method} ${path}`)
    } catch (e) {
      return problem(res, 500, 'Mock error', String(e))
    }
  }
}

export function mockApi(): Plugin {
  const handler = mockHandler()
  return {
    name: 'storyteller-mock-api',
    configureServer(server) { server.middlewares.use((req, res, next) => { void handler(req, res, next) }) },
  }
}
