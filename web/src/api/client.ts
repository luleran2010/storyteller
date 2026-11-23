// HTTP client for the Storyteller API (plan 5). Errors are RFC 7807 problem JSON and become ApiError; POST streams
// (chat, narrative draft) are read with fetch + a readable stream, because EventSource only supports GET.
import type { components } from './schema'

export type Schemas = components['schemas']

export class ApiError extends Error {
  constructor(public status: number, public title: string, public detail: unknown) {
    super(typeof detail === 'string' ? detail : title)
  }
}

let onUnauthorized: (() => void) | null = null
export function setUnauthorizedHandler(fn: () => void) { onUnauthorized = fn }

export function qs(params?: Record<string, unknown>): string {
  if (!params) return ''
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

async function fail(res: Response): Promise<never> {
  let body: { title?: string; detail?: unknown } = {}
  try { body = await res.json() } catch { /* not JSON */ }
  if (res.status === 401 && onUnauthorized) onUnauthorized()
  throw new ApiError(res.status, body.title ?? res.statusText, body.detail ?? body.title ?? res.statusText)
}

export async function api<T>(method: string, path: string,
  opts: { query?: Record<string, unknown>; body?: unknown } = {}): Promise<T> {
  const res = await fetch(`/api${path}${qs(opts.query)}`, {
    method,
    credentials: 'same-origin',
    headers: opts.body !== undefined ? { 'content-type': 'application/json' } : undefined,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  })
  if (!res.ok) await fail(res)
  return res.json() as Promise<T>
}

export const get = <T>(path: string, query?: Record<string, unknown>) => api<T>('GET', path, { query })
export const post = <T>(path: string, body?: unknown) => api<T>('POST', path, { body: body ?? {} })
export const put = <T>(path: string, body?: unknown) => api<T>('PUT', path, { body })
export const patch = <T>(path: string, body?: unknown) => api<T>('PATCH', path, { body })
export const del = <T>(path: string) => api<T>('DELETE', path)

/** Split an SSE byte stream into the JSON payloads of its `data:` lines. Exported for tests. */
export function sseParser() {
  let buf = ''
  return (chunk: string): unknown[] => {
    buf += chunk.replace(/\r\n/g, '\n')
    const out: unknown[] = []
    let i: number
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const block = buf.slice(0, i)
      buf = buf.slice(i + 2)
      const data = block.split('\n').filter(l => l.startsWith('data:')).map(l => l.slice(5).trimStart()).join('\n')
      if (data) out.push(JSON.parse(data))
    }
    return out
  }
}

/** POST a request and yield each server-sent event's JSON payload until the stream ends or `signal` aborts. */
export async function* stream<E = Record<string, unknown>>(path: string, body: unknown,
  signal?: AbortSignal): AsyncGenerator<E> {
  const res = await fetch(`/api${path}`, {
    method: 'POST', credentials: 'same-origin', signal,
    headers: { 'content-type': 'application/json', accept: 'text/event-stream' },
    body: JSON.stringify(body),
  })
  if (!res.ok) await fail(res)
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader()
  const parse = sseParser()
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    for (const ev of parse(value)) yield ev as E
  }
}
