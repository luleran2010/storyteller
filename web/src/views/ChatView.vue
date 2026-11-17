<script setup lang="ts">
// Chat (plan 3.6), ported from the Kompass page: conversations per user with project scope, SSE answers with
// citation chips and sentence flags, focus ("Ask about…"), suggestions, feedback and hand-offs.
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Plus, Send, Square, X, Trash2, Filter, Crosshair, Calculator, FileText, Briefcase, Box, FilePenLine } from 'lucide-vue-next'
import { ApiError, del, get, post, stream } from '@/api/client'
import type { ChatEvent, Conversation, ConversationDetail, DoneEvent, FactRef, TraceRow, Document } from '@/api/types'
import { useScope, useProjects } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { basename, relativeDay } from '@/lib/format'
import { focusSuggestions } from '@/lib/chat'
import ChatAnswer, { type ToolActivity } from '@/components/ChatAnswer.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import { t } from '@/strings'

const route = useRoute()
const router = useRouter()
const qc = useQueryClient()
const session = useSession()
const ui = useUi()
const { projectId: scopeProject } = useScope()
const projects = useProjects()

const convId = computed(() => (typeof route.params.id === 'string' && route.params.id ? route.params.id : null))

// -- conversation list --------------------------------------------------------------------------------------------
const filter = ref<string>(scopeProject.value ?? '')
watch(scopeProject, p => { filter.value = p ?? '' })
const list = useQuery({
  queryKey: computed(() => ['conversations', filter.value]),
  queryFn: () => get<Conversation[]>('/conversations', filter.value ? { project: filter.value } : {}),
})
const detail = useQuery({
  queryKey: computed(() => ['conversation', convId.value]),
  queryFn: () => get<ConversationDetail>(`/conversations/${convId.value}`),
  enabled: computed(() => !!convId.value),
})
const conversation = computed(() => (convId.value ? detail.data.value : null))
useCrumbs(() => [{ label: t.nav.chat, to: { name: 'chat' } }, ...(conversation.value ? [{ label: conversation.value.title ?? 'New conversation' }] : [])])

const confirmDelete = ref<string | null>(null)
async function remove(id: string) {
  try {
    await del(`/conversations/${id}`)
    confirmDelete.value = null
    qc.invalidateQueries({ queryKey: ['conversations'] })
    if (id === convId.value) router.push({ name: 'chat', query: keepQuery() })
  } catch (e) { ui.fail(e) }
}
function keepQuery() { return scopeProject.value ? { project: scopeProject.value } : {} }

// -- focus (plan 3.6) ---------------------------------------------------------------------------------------------
const focus = computed(() => (typeof route.query.focus === 'string' ? route.query.focus : null))
const focusKind = computed(() => focus.value?.split(':')[0] ?? null)
const focusId = computed(() => focus.value?.slice((focusKind.value?.length ?? 0) + 1) ?? null)
function setFocus(f: string | null) {
  const query = { ...route.query }
  if (f) query.focus = f
  else delete query.focus
  router.replace({ query })
  pickerOpen.value = false
}
const pickerOpen = ref(false)
const pickKind = ref<'trace' | 'document' | 'project' | 'entity' | 'narrative'>('trace')
const pickId = ref('')
const traces = useQuery({ queryKey: ['calcs', {}], queryFn: () => get<TraceRow[]>('/calcs'), enabled: computed(() => pickerOpen.value || focusKind.value === 'trace') })
const documents = useQuery({ queryKey: ['documents', {}], queryFn: () => get<Document[]>('/documents'), enabled: computed(() => pickerOpen.value && pickKind.value === 'document') })
const entities = useQuery({ queryKey: ['entities'], queryFn: () => get<{ id: string; name: string; type: string }[]>('/entities'), enabled: computed(() => pickerOpen.value && pickKind.value === 'entity') })
const narratives = useQuery({ queryKey: ['narratives', {}], queryFn: () => get<{ id: string; request: string }[]>('/narratives'), enabled: computed(() => pickerOpen.value && pickKind.value === 'narrative') })

function traceLabel(r: TraceRow) {
  const p = Object.values(r.params).map(v => (Array.isArray(v) ? v.join('+') : String(v))).join(', ')
  return `${r.module}${p ? ` (${p})` : ''}${r.scenario !== 'reported' ? ` · ${r.scenario}` : ''}`
}
const pickOptions = computed<{ id: string; label: string }[]>(() => {
  switch (pickKind.value) {
    case 'trace': return (traces.data.value ?? []).map(r => ({ id: r.trace_id, label: traceLabel(r) }))
    case 'document': return (documents.data.value ?? []).map(d => ({ id: d.id, label: d.title ?? d.id }))
    case 'project': return (projects.data.value ?? []).map(p => ({ id: p.id, label: p.name }))
    case 'entity': return (entities.data.value ?? []).map(e => ({ id: e.id, label: `${e.id} · ${e.name} (${e.type})` }))
    case 'narrative': return (narratives.data.value ?? []).map(n => ({ id: n.id, label: n.request.slice(0, 80) }))
  }
  return []
})
const focusIcon = computed(() => ({ trace: Calculator, document: FileText, project: Briefcase, entity: Box, narrative: FilePenLine }[focusKind.value ?? ''] ?? Crosshair))
const focusLabel = computed(() => {
  const id = focusId.value ?? ''
  switch (focusKind.value) {
    case 'trace': { const r = traces.data.value?.find(x => x.trace_id === id); return r ? traceLabel(r) : id }
    case 'project': return projects.data.value?.find(p => p.id === id)?.name ?? id
    case 'document': return basename(id)
    default: return id
  }
})
const suggestions = computed(() => focusSuggestions(focusKind.value))

// -- sending and streaming ----------------------------------------------------------------------------------------
interface LiveTurn {
  message: string; focus: string | null; text: string; facts: Record<string, FactRef>; tools: ToolActivity[]
  checking: boolean; done: DoneEvent | null; error: string | null; at: string; conversation: string
}
const live = ref<LiveTurn | null>(null)
const input = ref('')
const abort = ref<AbortController | null>(null)
const running = computed(() => abort.value !== null)
const thread = ref<HTMLElement>()

const turns = computed(() => {
  const persisted = conversation.value?.turns ?? []
  const showLive = live.value && live.value.conversation === convId.value &&
    !(live.value.done?.turn_id && persisted.some(p => p.id === live.value!.done!.turn_id))
  return { persisted, live: showLive ? live.value : null }
})

async function scrollDown() {
  await nextTick()
  thread.value?.scrollTo({ top: thread.value.scrollHeight })
}
watch(() => [turns.value.persisted.length, live.value?.text.length, live.value?.done], scrollDown)

async function send(text = input.value) {
  const message = text.trim()
  if (!message || running.value) return
  let cid = convId.value
  try {
    if (!cid) {
      const project = focusKind.value === 'project' ? focusId.value : scopeProject.value
      const conv = await post<Conversation>('/conversations', { project })
      cid = conv.id
      await router.replace({ name: 'chat', params: { id: cid }, query: route.query })
      qc.invalidateQueries({ queryKey: ['conversations'] })
    }
  } catch (e) { ui.fail(e); return }
  input.value = ''
  const ctrl = new AbortController()
  abort.value = ctrl
  const turn: LiveTurn = { message, focus: focus.value, text: '', facts: {}, tools: [], checking: false, done: null, error: null,
    at: new Date().toISOString(), conversation: cid }
  live.value = turn
  let resetText = false
  try {
    for await (const ev of stream<ChatEvent>('/chat', { conversation_id: cid, message, focus: focus.value ?? undefined }, ctrl.signal)) {
      const cur = live.value!
      switch (ev.type) {
        case 'text':
          if (resetText) { cur.text = ''; resetText = false }
          cur.text += ev.text
          break
        case 'facts': cur.facts = { ...cur.facts, ...ev.facts }; break
        case 'tool_call': cur.tools.push({ id: ev.id, name: ev.name, input: ev.input }); break
        case 'tool_result': {
          const tl = cur.tools.find(x => x.id === ev.id)
          if (tl) { tl.ok = !ev.is_error; tl.preview = ev.preview }
          break
        }
        case 'repair': cur.checking = true; resetText = true; break
        case 'done': cur.done = ev; cur.text = ev.text; cur.checking = false; break
        case 'error': cur.error = ev.message; break
      }
    }
  } catch (e) {
    if (ctrl.signal.aborted) live.value!.error = 'Stopped. The answer was not saved.'
    else live.value!.error = e instanceof ApiError ? `${e.title}: ${e.message}` : String((e as Error).message ?? e)
  } finally {
    abort.value = null
    if (live.value) live.value.checking = false
    qc.invalidateQueries({ queryKey: ['conversation', cid] })
    qc.invalidateQueries({ queryKey: ['conversations'] })
  }
}
function stop() { abort.value?.abort() }
onBeforeUnmount(stop)

function newChat() {
  router.push({ name: 'chat', query: route.query })
  live.value = null
}
function onKey(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send() }
}
</script>

<template>
  <div class="chat">
    <aside class="convs" aria-label="Conversations">
      <div class="row head"><h3>Conversations</h3><span class="spacer" />
        <button class="btn" data-testid="new-chat" @click="newChat"><Plus class="ico" />New chat</button></div>
      <label class="filter"><Filter class="ico" /><span class="sr-only">Filter by project</span>
        <select v-model="filter" class="select" data-testid="conv-filter">
          <option value="">Project: All</option>
          <option v-for="p in projects.data.value ?? []" :key="p.id" :value="p.id">Project: {{ p.name }}</option>
        </select>
      </label>
      <QueryState :loading="list.isLoading.value" :error="list.error.value" :empty="!list.data.value?.length"
        empty-text="No conversations yet." @retry="list.refetch()">
        <ul class="conv-list">
          <li v-for="c in list.data.value" :key="c.id" :class="{ active: c.id === convId }">
            <RouterLink :to="{ name: 'chat', params: { id: c.id }, query: keepQuery() }" class="conv">
              <span class="title">{{ c.title ?? 'New conversation' }}</span>
              <span class="row meta"><span class="caption">{{ relativeDay(c.updated_at) }}</span>
                <ProjectChip v-if="c.project_id" :id="c.project_id" /></span>
            </RouterLink>
            <button v-if="confirmDelete !== c.id" class="btn link icon del" :aria-label="`Delete ${c.title ?? 'conversation'}`" @click="confirmDelete = c.id"><Trash2 class="ico" /></button>
            <span v-else class="row confirm"><button class="btn sm danger" @click="remove(c.id)">Delete</button>
              <button class="btn link sm" @click="confirmDelete = null">{{ t.common.cancel }}</button></span>
          </li>
        </ul>
      </QueryState>
    </aside>

    <section class="thread-wrap">
      <div ref="thread" class="thread">
        <div class="inner">
          <QueryState v-if="convId" :loading="detail.isLoading.value" :error="detail.error.value" @retry="detail.refetch()">
            <template v-for="tn in turns.persisted" :key="tn.id">
              <div class="user-msg">{{ tn.message }}</div>
              <ChatAnswer :text="tn.done?.text ?? ''" :done="tn.done" :tools="(tn.done?.tool_calls as { tool: string; input: unknown; ok: boolean }[] ?? []).map(x => ({ name: x.tool, input: x.input, ok: x.ok }))"
                :at="tn.created_at" :project-id="tn.done?.project" :error="tn.done ? null : 'This answer did not finish.'" />
            </template>
          </QueryState>
          <template v-if="turns.live">
            <div class="user-msg">{{ turns.live.message }}</div>
            <ChatAnswer :text="turns.live.text" :done="turns.live.done" :facts="turns.live.facts" :tools="turns.live.tools"
              :running="running" :checking="turns.live.checking" :error="turns.live.error" :at="turns.live.at"
              :project-id="turns.live.done?.project" />
          </template>
          <div v-if="!convId || (!turns.persisted.length && !turns.live)" class="empty-state">
            <h2>Ask about calculations, documents or projects</h2>
            <p class="muted">Every number in an answer links back to its evidence. Numbers that are not verified against a source are shown in grey.</p>
            <div class="suggest">
              <button v-for="s in suggestions" :key="s" class="btn sugg" :disabled="!session.can('chat')" @click="send(s)">{{ s }}</button>
            </div>
          </div>
        </div>
      </div>

      <div class="composer">
        <div class="row focus-row">
          <span v-if="focus" class="chip focus" data-testid="focus-chip"><component :is="focusIcon" />About: {{ focusLabel }}
            <button class="btn link icon x" aria-label="Clear focus" @click="setFocus(null)"><X /></button></span>
          <span v-if="conversation?.project_id" class="caption">Conversation scope:</span>
          <ProjectChip v-if="conversation?.project_id" :id="conversation.project_id" />
          <div class="picker-wrap">
            <button class="btn link sm" :aria-expanded="pickerOpen" @click="pickerOpen = !pickerOpen"><Crosshair class="ico" />Ask about…</button>
            <div v-if="pickerOpen" class="picker panel">
              <select v-model="pickKind" class="select" aria-label="Kind" @change="pickId = ''">
                <option value="trace">Calculation</option><option value="document">Document</option>
                <option value="project">Project</option><option value="entity">Entity</option><option value="narrative">Narrative</option>
              </select>
              <select v-model="pickId" class="select" aria-label="Item">
                <option value="" disabled>Choose…</option>
                <option v-for="o in pickOptions" :key="o.id" :value="o.id">{{ o.label }}</option>
              </select>
              <button class="btn primary sm" :disabled="!pickId" @click="setFocus(`${pickKind}:${pickId}`)">Set focus</button>
            </div>
          </div>
        </div>
        <div v-if="convId && (turns.persisted.length || turns.live) && !running" class="row followups">
          <button v-for="s in suggestions.slice(0, 3)" :key="s" class="btn link sm" @click="send(s)">{{ s }}</button>
        </div>
        <div class="box" :class="{ disabled: !session.can('chat') }">
          <textarea v-model="input" class="ta" rows="2" :disabled="running || !session.can('chat')" data-testid="chat-input"
            :placeholder="session.can('chat') ? 'Ask about calculations, documents or projects…' : t.common.notAllowed"
            aria-label="Message" @keydown="onKey" />
          <button v-if="running" class="btn send stop" aria-label="Stop" data-testid="stop" @click="stop"><Square class="ico" /></button>
          <button v-else class="btn primary send" aria-label="Send" data-testid="send" :disabled="!input.trim() || !session.can('chat')" @click="send()"><Send class="ico" /></button>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.chat { display: grid; grid-template-columns: 304px minmax(0, 1fr); height: 100%; }
.convs { border-right: 1px solid var(--border-subtle); background: var(--bg-surface); padding: var(--space-4) var(--space-3); display: flex; flex-direction: column; gap: var(--space-3); overflow-y: auto; }
.head { padding: 0 var(--space-1); }
.ico { width: 16px; height: 16px; flex: none; }
.filter { display: flex; align-items: center; gap: var(--space-2); }
.filter .select { flex: 1; min-width: 0; }
.conv-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 2px; }
.conv-list li { position: relative; border-radius: var(--radius-md); }
.conv-list li:hover, .conv-list li.active { background: var(--bg-selected); }
.conv { display: flex; flex-direction: column; gap: 4px; padding: var(--space-2) var(--space-3); color: var(--text-primary); text-decoration: none; padding-right: 36px; }
.conv:hover { text-decoration: none; }
li.active .title { color: var(--text-link); font-weight: var(--font-weight-semibold); }
.title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.meta { gap: var(--space-2); }
.del { position: absolute; right: 4px; top: 6px; opacity: 0; }
li:hover .del, .del:focus-visible { opacity: 1; }
.confirm { position: absolute; right: 4px; top: 6px; background: var(--bg-surface); border-radius: var(--radius-sm); padding: 2px; }
.thread-wrap { display: flex; flex-direction: column; min-height: 0; }
.thread { flex: 1; overflow-y: auto; }
.inner { max-width: 820px; margin: 0 auto; padding: var(--space-6) var(--space-6) var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.user-msg { align-self: flex-end; max-width: 80%; background: var(--bg-selected); padding: var(--space-3) var(--space-4); border-radius: var(--radius-md); font-size: var(--font-size-md); white-space: pre-wrap; }
.empty-state { margin-top: 10vh; text-align: center; display: flex; flex-direction: column; gap: var(--space-2); align-items: center; }
.suggest { display: flex; flex-wrap: wrap; gap: var(--space-2); justify-content: center; margin-top: var(--space-3); max-width: 640px; }
.sugg { height: auto; padding: var(--space-2) var(--space-3); white-space: normal; text-align: left; font-weight: var(--font-weight-regular); }
.composer { max-width: 820px; width: 100%; margin: 0 auto; padding: var(--space-2) var(--space-6) var(--space-4); display: flex; flex-direction: column; gap: var(--space-2); }
.focus-row { gap: var(--space-2); }
.focus { max-width: 420px; padding-right: 0; }
.x { width: 20px; height: 18px; }
.x svg { width: 12px; height: 12px; }
.picker-wrap { position: relative; }
.picker { position: absolute; bottom: 32px; left: 0; z-index: 20; width: 420px; padding: var(--space-3); display: flex; flex-direction: column; gap: var(--space-2); box-shadow: 0 8px 24px rgb(0 0 0 / 0.16); }
.followups { gap: var(--space-1); }
.followups .btn { font-weight: var(--font-weight-regular); }
.box { display: flex; align-items: flex-end; gap: var(--space-2); padding: var(--space-2); background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-md); }
.box:focus-within { outline: 2px solid var(--focus-ring); outline-offset: -1px; }
.ta { flex: 1; border: 0; resize: none; font: inherit; font-size: var(--font-size-md); color: var(--text-primary); background: transparent; padding: var(--space-1) var(--space-2); outline: none; }
.send { width: 36px; height: 36px; padding: 0; justify-content: center; }
.stop { color: var(--action-danger); }
</style>
