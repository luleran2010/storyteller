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
}

export function createMockState() {
  return {
    sessions: new Map<string, string>(),
    conversations: new Map<string, Conv>(),
    overrides: [] as Json[],
    /** test hook: delay between replayed events in ms */
    delay: Number(process.env.MOCK_DELAY ?? 25),
  }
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
        return send(res, 200, { id: u.id, name: u.name, role: u.role })
      }
      if (path === '/api/auth/logout') {
        if (token) state.sessions.delete(token)
        res.setHeader('set-cookie', 'st_session=; Max-Age=0; Path=/')
        return send(res, 200, { ok: true })
      }
      if (path === '/api/__mock/state' && method === 'POST') {   // test hook
        const b = await body(req)
        if (typeof b.delay === 'number') state.delay = b.delay
        if (b.reset) state.conversations.clear()
        return send(res, 200, { ok: true })
      }
      if (!user) return problem(res, 401, 'Not signed in', 'sign in first')
      if (path === '/api/me') return send(res, 200, { id: user.id, name: user.name, role: user.role })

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
        for (const c of state.conversations.values()) {
          const turn = c.turns.find(t => t.id === owner)
          const flags = ((turn?.done as Json | null)?.consistency as { flags?: Json[] } | undefined)?.flags ?? []
          const f = flags.find(x => x.id === flagId)
          if (f) return send(res, 200, { kind: 'flag', owner, ...f })
        }
        return problem(res, 404, 'Not found', `unknown flag ${marker}`)
      }

      // -- everything else: recorded fixtures --------------------------------------------------------------------
      if (method === 'GET') {
        const data = fixture(pq)
        if (data === undefined) return problem(res, 404, 'Not found', `no fixture for ${pq}`)
        if (data && typeof data === 'object' && '__html' in (data as Json)) return send(res, 200, (data as Json).__html, 'text/html')
        return send(res, 200, data)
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
