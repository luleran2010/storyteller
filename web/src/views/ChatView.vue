<script setup lang="ts">
// Chat (plan 3.6), ported from the Kompass page: conversations per user with project scope, SSE answers with
// citation chips and sentence flags, focus ("Ask about…"), suggestions, feedback and hand-offs.
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { SendHorizontal, X, Trash2, Filter, Crosshair, Calculator, FileText, Briefcase, Layers, FilePenLine, Search, ChevronDown, CircleHelp, BotMessageSquare } from 'lucide-vue-next'
import { ApiError, del, get, patch, post, stream } from '@/api/client'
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
// the open conversation is listed even when the project filter leaves it out (first, marked "not in this filter")
const rows = computed<(Conversation & { outside?: boolean })[]>(() => {
  const l = list.data.value ?? []
  const d = detail.data.value
  if (!d || d.id !== convId.value || l.some(c => c.id === d.id)) return l
  const { turns: _turns, ...conv } = d
  return [{ ...conv, outside: true }, ...l]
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

// -- project chip: the project the conversation is answered in. Before the first message it follows the top bar's
// project (none for "All projects") until changed here; in a conversation it is the conversation's scope, and changing
// it rescopes the conversation for the next message.
const draftProject = ref<string | null>(scopeProject.value)
watch(scopeProject, p => { if (!convId.value) draftProject.value = p })
watch(convId, id => { if (!id) draftProject.value = scopeProject.value })
const savingProject = ref(false)
const chatProject = computed<string>({
  // a project focus sets the scope when the message is sent
  get: () => (focusKind.value === 'project' ? focusId.value : conversation.value ? conversation.value.project_id : draftProject.value) ?? '',
  set: async v => {
    const project = v || null
    if (!conversation.value) { draftProject.value = project; return }
    savingProject.value = true
    try {
      const c = await patch<ConversationDetail>(`/conversations/${conversation.value.id}`, { project })
      qc.setQueryData(['conversation', c.id], c)
      qc.invalidateQueries({ queryKey: ['conversations'] })
    } catch (e) { ui.fail(e) } finally { savingProject.value = false }
  },
})
const chatProjectName = computed(() => {
  const p = projects.data.value?.find(x => x.id === chatProject.value)
  return p ? (p.name.split(': ')[0].trim() || p.name) : chatProject.value ? chatProject.value : 'No project'
})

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
// no Project kind: the conversation's project is its scope (the project chip beside the picker); a project link still
// focuses one
const pickKind = ref<'trace' | 'document' | 'entity' | 'narrative'>('trace')
const pickId = ref('')
// in a project conversation (or, before the first message, with a project selected) the calculations offered are the
// project's own; traces a recompute replaced are left out
const pickProject = computed(() => chatProject.value || null)
const traces = useQuery({
  queryKey: computed(() => ['calcs', pickProject.value ? { project: pickProject.value } : {}]),
  queryFn: () => get<TraceRow[]>('/calcs', pickProject.value ? { project: pickProject.value } : {}),
  enabled: computed(() => pickerOpen.value || focusKind.value === 'trace'),
})
// documents, entities and narratives follow the same project as the calculations
const scopeParams = computed(() => (pickProject.value ? { project: pickProject.value } : {}))
const documents = useQuery({
  queryKey: computed(() => ['documents', scopeParams.value]), queryFn: () => get<Document[]>('/documents', scopeParams.value),
  enabled: computed(() => pickerOpen.value && pickKind.value === 'document'),
})
const entities = useQuery({ queryKey: ['entities'], queryFn: () => get<{ id: string; name: string; type: string }[]>('/entities'), enabled: computed(() => pickerOpen.value && pickKind.value === 'entity') })
// a project's entities: its members, its documents' main entities, what they link to, and the general types (the API)
const projectEntities = useQuery({
  queryKey: computed(() => ['project-entities', pickProject.value]), staleTime: 60_000,
  queryFn: () => get<string[]>(`/projects/${encodeURIComponent(pickProject.value!)}/entities`),
  enabled: computed(() => pickerOpen.value && pickKind.value === 'entity' && !!pickProject.value),
})
const narratives = useQuery({
  queryKey: computed(() => ['narratives', pickProject.value ?? '']), queryFn: () => get<{ id: string; request: string }[]>('/narratives', scopeParams.value),
  enabled: computed(() => pickerOpen.value && pickKind.value === 'narrative'),
})

function traceLabel(r: TraceRow) {
  const p = Object.values(r.params).map(v => (Array.isArray(v) ? v.join('+') : String(v))).join(', ')
  return `${r.module}${p ? ` (${p})` : ''}${r.scenario !== 'reported' ? ` · ${r.scenario}` : ''}`
}
const pickOptions = computed<{ id: string; label: string }[]>(() => {
  switch (pickKind.value) {
    case 'trace': return (traces.data.value ?? []).filter(r => !r.superseded_by).map(r => ({ id: r.trace_id, label: traceLabel(r) }))
    case 'document': return (documents.data.value ?? []).map(d => ({ id: d.id, label: d.title ?? d.id }))
    case 'entity': {
      const allowed = pickProject.value ? new Set(projectEntities.data.value ?? []) : null
      return (entities.data.value ?? []).filter(e => !allowed || allowed.has(e.id)).map(e => ({ id: e.id, label: `${e.id} · ${e.name} (${e.type})` }))
    }
    case 'narrative': return (narratives.data.value ?? []).map(n => ({ id: n.id, label: n.request.slice(0, 80) }))
  }
  return []
})
// "No calculations in Tender T1 yet" when the project has none of the chosen kind
const KIND_WORD: Record<string, string> = { trace: 'calculations', document: 'documents', entity: 'entities', narrative: 'narratives' }
const emptyText = computed(() => {
  const loaded = { trace: traces, document: documents, entity: projectEntities, narrative: narratives }[pickKind.value as string]
  if (!pickProject.value || !loaded?.isSuccess.value || pickOptions.value.length || !KIND_WORD[pickKind.value]) return null
  return `No ${KIND_WORD[pickKind.value]} in ${projects.data.value?.find(p => p.id === pickProject.value)?.name ?? pickProject.value} yet`
})
const focusIcon = computed(() => ({ trace: Calculator, document: FileText, project: Briefcase, entity: Layers, narrative: FilePenLine }[focusKind.value ?? ''] ?? Crosshair))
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
      const project = focusKind.value === 'project' ? focusId.value : draftProject.value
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
    <!-- conversation list (304 px); stays while the evidence drawer is open over the page -->
    <aside class="convs" aria-label="Conversations">
      <div class="head"><h2 class="convs-title">Conversations</h2>
        <button class="btn" data-testid="new-chat" @click="newChat">New chat</button></div>
      <label class="filter"><Filter class="ico" aria-hidden="true" /><span class="sr-only">Filter by project</span>
        <select v-model="filter" class="filter-select" data-testid="conv-filter">
          <option value="">Project: All</option>
          <option v-for="p in projects.data.value ?? []" :key="p.id" :value="p.id">Project: {{ p.name }}</option>
        </select>
      </label>
      <QueryState :loading="list.isLoading.value" :error="list.error.value" :empty="!rows.length"
        empty-text="No conversations yet." @retry="list.refetch()">
        <!-- ST / Chat / ConversationItem (default · active · hover · focused) -->
        <ul class="conv-list">
          <li v-for="c in rows" :key="c.id" :class="{ active: c.id === convId }" :data-testid="c.outside ? 'conv-outside' : undefined">
            <RouterLink :to="{ name: 'chat', params: { id: c.id }, query: keepQuery() }" class="conv" :aria-current="c.id === convId ? 'page' : undefined">
              <span class="title">{{ c.title ?? 'New conversation' }}</span>
              <span class="meta"><span class="caption">{{ relativeDay(c.updated_at) }}</span>
                <ProjectChip v-if="c.project_id" :id="c.project_id" />
                <span v-if="c.outside" class="caption outside">{{ c.project_id ? '' : 'company level · ' }}not in this filter</span></span>
            </RouterLink>
            <!-- not in the design; kept so conversations can still be deleted (appears on hover and focus) -->
            <button v-if="confirmDelete !== c.id" class="icon-btn del" :aria-label="`Delete ${c.title ?? 'conversation'}`" @click="confirmDelete = c.id"><Trash2 /></button>
            <span v-else class="confirm"><button class="btn sm danger" @click="remove(c.id)">Delete</button>
              <button class="btn ghost sm" @click="confirmDelete = null">{{ t.common.cancel }}</button></span>
          </li>
        </ul>
      </QueryState>
    </aside>

    <section class="thread-wrap">
      <div ref="thread" class="thread">
        <div class="inner">
          <QueryState v-if="convId" :loading="detail.isLoading.value" :error="detail.error.value" @retry="detail.refetch()">
            <template v-for="tn in turns.persisted" :key="tn.id">
              <div class="user-msg"><div class="bubble">{{ tn.message }}</div></div>
              <ChatAnswer :text="tn.done?.text ?? ''" :done="tn.done" :tools="(tn.done?.tool_calls as { tool: string; input: unknown; ok: boolean }[] ?? []).map(x => ({ name: x.tool, input: x.input, ok: x.ok }))"
                :at="tn.created_at" :project-id="tn.done?.project" :error="tn.done ? null : 'This answer did not finish.'" />
            </template>
          </QueryState>
          <template v-if="turns.live">
            <div class="user-msg"><div class="bubble">{{ turns.live.message }}</div></div>
            <ChatAnswer :text="turns.live.text" :done="turns.live.done" :facts="turns.live.facts" :tools="turns.live.tools"
              :running="running" :checking="turns.live.checking" :error="turns.live.error" :at="turns.live.at"
              :project-id="turns.live.done?.project" />
          </template>
          <!-- empty state + ST / Chat / Suggestions (S2a) -->
          <div v-if="!convId || (!turns.persisted.length && !turns.live)" class="empty-state">
            <span class="empty-icon" aria-hidden="true"><BotMessageSquare /></span>
            <h2>Ask Storyteller</h2>
            <p>Every number in an answer links to its source. Click a number to see where it comes from.</p>
            <div class="suggest">
              <button v-for="s in suggestions" :key="s" type="button" class="sugg" :disabled="!session.can('chat')" @click="send(s)">
                <CircleHelp aria-hidden="true" />{{ s }}</button>
            </div>
          </div>
        </div>
      </div>

      <!-- ST / Chat / Input (idle · running): context chips over the field -->
      <div class="composer">
        <div class="context">
          <span v-if="focus" class="focus-chip" data-testid="focus-chip"><component :is="focusIcon" aria-hidden="true" />About: {{ focusLabel }}
            <button class="x" aria-label="Clear focus" @click="setFocus(null)"><X /></button></span>
          <label class="focus-chip project-chip" :class="{ none: !chatProject }" data-testid="chat-project"
            :title="chatProject ? 'Answered in this project\'s scope' : 'Company level: no project scope'">
            <Briefcase aria-hidden="true" /><span class="pc-text">{{ chatProjectName }}</span><ChevronDown aria-hidden="true" />
            <select v-model="chatProject" class="pc-select" aria-label="Project" :disabled="running || savingProject || focusKind === 'project'">
              <option value="">No project</option>
              <option v-for="p in projects.data.value ?? []" :key="p.id" :value="p.id">{{ p.name }}</option>
            </select>
          </label>
          <div v-if="!focus" class="picker-wrap">
            <button type="button" class="focus-chip picker-btn" :aria-expanded="pickerOpen" @click="pickerOpen = !pickerOpen">
              <Search aria-hidden="true" />Ask about… (calculation, document, entity, narrative)<ChevronDown aria-hidden="true" /></button>
            <div v-if="pickerOpen" class="picker">
              <select v-model="pickKind" class="select" aria-label="Kind" @change="pickId = ''">
                <option value="trace">Calculation</option><option value="document">Document</option>
                <option value="entity">Entity</option><option value="narrative">Narrative</option>
              </select>
              <select v-model="pickId" class="select" aria-label="Item" data-testid="focus-item">
                <option value="" disabled>{{ emptyText ?? 'Choose…' }}</option>
                <option v-for="o in pickOptions" :key="o.id" :value="o.id">{{ o.label }}</option>
              </select>
              <button class="btn primary" :disabled="!pickId" @click="setFocus(`${pickKind}:${pickId}`)">Set focus</button>
            </div>
          </div>
        </div>
        <div class="input-field" :class="{ running, disabled: !session.can('chat') }">
          <textarea v-model="input" class="ta" rows="1" :disabled="running || !session.can('chat')" data-testid="chat-input"
            :placeholder="running ? 'Answer in progress…' : session.can('chat') ? 'Ask about calculations, documents or projects…' : session.whyNot('chat')"
            aria-label="Message" @keydown="onKey" />
          <button v-if="running" class="stop" data-testid="stop" @click="stop"><span class="stop-sq" aria-hidden="true" />Stop</button>
          <button v-else class="send" aria-label="Send" data-testid="send" :disabled="!input.trim() || !session.can('chat')" @click="send()"><SendHorizontal /></button>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.chat { display: grid; grid-template-columns: 304px minmax(0, 1fr); height: 100%; }
/* conversation list: bg.surface, padding 16 12, right edge */
.convs { border-right: 1px solid var(--border-subtle); background: var(--bg-surface); padding: var(--space-4) var(--space-3); display: flex; flex-direction: column; gap: var(--space-2); overflow-y: auto; }
.head { display: flex; align-items: center; gap: var(--space-2); padding-left: var(--space-1); }
.outside { font-style: italic; }
.convs-title { flex: 1; font-size: var(--font-size-lg); line-height: 1.33; }
.ico { width: 14px; height: 14px; flex: none; }
/* project filter: 280 × 32 box with filter icon, label and chevron */
.filter { position: relative; display: flex; align-items: center; color: var(--icon-default); }
.filter .ico { position: absolute; left: 10px; pointer-events: none; }
.filter-select {
  appearance: none; -webkit-appearance: none; width: 100%; height: 32px; padding: 0 30px 0 28px; font: inherit; color: var(--text-primary);
  background: var(--bg-surface) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='14' height='14'%3E%3Cpath fill='%234D4D4D' d='M12 13.17l4.95-4.95 1.41 1.42L12 16 5.64 9.64l1.41-1.42z'/%3E%3C/svg%3E") no-repeat right 10px center / 14px;
  border: 1px solid var(--border-default); border-radius: var(--radius-sm); cursor: pointer;
}
.filter-select:focus { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: -1px; }
.conv-list { list-style: none; margin: var(--space-2) 0 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.conv-list li { position: relative; border-radius: var(--radius-sm); }
.conv-list li:hover { background: var(--bg-muted); }
.conv-list li.active { background: var(--bg-selected); }
/* item: padding 8 12, gap 4; title body (active: label + text.link), meta: date caption + project chip */
.conv { display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-2) var(--space-3); padding-right: 40px; color: var(--text-primary); text-decoration: none; border-radius: var(--radius-sm); }
.conv:hover { text-decoration: none; }
.conv:focus-visible { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: -2px; }
li.active .title { color: var(--text-link); font-weight: var(--font-weight-semibold); }
.title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.meta { display: flex; align-items: center; gap: var(--space-2); min-height: 18px; }
.del { position: absolute; right: 4px; top: 4px; opacity: 0; }
li:hover .del, .del:focus-visible { opacity: 1; }
.confirm { position: absolute; right: 4px; top: 4px; display: flex; gap: 4px; background: var(--bg-surface); border-radius: var(--radius-sm); padding: 2px; }
/* chat column: message stream 760 wide, 24 px from the top; input 76 px, 24 px from the bottom */
.thread-wrap { display: flex; flex-direction: column; min-height: 0; }
.thread { flex: 1; overflow-y: auto; }
.inner { max-width: 760px; margin: 0 auto; padding: var(--space-6) 0 var(--space-4); display: flex; flex-direction: column; gap: var(--space-6); }
.with-panel .inner, .with-panel .composer { margin: 0 18px; max-width: 760px; }
/* ST / Chat / UserMessage: bubble 480 max, bg.selected, radius 8, padding 10 14, 16 px */
.user-msg { display: flex; justify-content: flex-end; }
.bubble { max-width: 480px; background: var(--bg-selected); padding: 10px 14px; border-radius: var(--radius-md); font-size: var(--font-size-md); line-height: 1.5; white-space: pre-wrap; }
.empty-state { margin-top: 22vh; text-align: center; display: flex; flex-direction: column; gap: var(--space-2); align-items: center; }
.empty-state p { color: var(--text-secondary); margin: 0; }
.empty-icon { width: 40px; height: 40px; border-radius: 50%; display: grid; place-items: center; background: var(--status-info-bg); color: var(--status-info-fg); }
.empty-icon svg { width: 24px; height: 24px; }
/* suggestions: pills, radius 999, padding 6 12, gap 6, question icon */
.suggest { display: flex; flex-wrap: wrap; gap: var(--space-2); justify-content: center; margin-top: var(--space-4); }
.sugg {
  display: inline-flex; align-items: center; gap: 6px; padding: 6px var(--space-3); font: inherit; color: var(--text-primary); text-align: left;
  background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: 999px; cursor: pointer;
}
.sugg svg { width: 14px; height: 14px; flex: none; color: var(--icon-default); }
.sugg:hover:not(:disabled) { background: var(--bg-muted); }
.sugg:disabled { color: var(--text-disabled); cursor: not-allowed; }
.composer { max-width: 760px; width: 100%; margin: 0 auto; padding: var(--space-2) 0 var(--space-6); display: flex; flex-direction: column; gap: var(--space-2); }
.context { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; min-height: 20px; }
/* focus chip: bg.muted, border.default, radius 4, padding 2 8, 12 semibold, icon 14 */
.focus-chip {
  display: inline-flex; align-items: center; gap: var(--space-1); height: 20px; padding: 2px var(--space-2); max-width: 520px;
  font: inherit; font-size: var(--font-size-xs); line-height: 16px; font-weight: var(--font-weight-semibold); color: var(--text-primary);
  background: var(--bg-muted); border: 1px solid var(--border-default); border-radius: var(--radius-sm); white-space: nowrap; overflow: hidden;
}
.focus-chip svg { width: 14px; height: 14px; flex: none; }
.picker-btn { cursor: pointer; font-weight: var(--font-weight-regular); color: var(--text-secondary); }
/* project chip: a focus chip over a transparent native select (keyboard and screen readers get the select) */
.project-chip { position: relative; cursor: pointer; }
.project-chip.none { font-weight: var(--font-weight-regular); color: var(--text-secondary); }
.project-chip:focus-within { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: 1px; }
.pc-text { overflow: hidden; text-overflow: ellipsis; }
.pc-select { position: absolute; inset: 0; width: 100%; opacity: 0; cursor: pointer; font: inherit; }
.pc-select:disabled { cursor: not-allowed; }
.x { display: inline-grid; place-items: center; width: 16px; height: 16px; padding: 0; border: 0; background: none; color: inherit; cursor: pointer; border-radius: 2px; }
.x:hover { background: var(--bg-surface); }
.picker-wrap { position: relative; }
.picker {
  position: absolute; bottom: 28px; left: 0; z-index: 20; width: 420px; padding: var(--space-3); display: flex; flex-direction: column; gap: var(--space-2);
  background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-md); box-shadow: 0 4px 16px rgb(0 0 0 / 0.16);
}
/* field: 48 px, bg.surface (running: bg.muted), border.default, radius 8, padding 8 12, gap 8 */
.input-field { display: flex; align-items: flex-end; gap: var(--space-2); padding: var(--space-2) var(--space-3); background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-md); }
.input-field.running { background: var(--bg-muted); }
.input-field:focus-within { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: -1px; }
.ta { flex: 1; min-height: 32px; max-height: 160px; border: 0; resize: none; font: inherit; font-size: var(--font-size-md); line-height: 1.5; color: var(--text-primary); background: transparent; padding: 4px 0; outline: none; field-sizing: content; }
.ta::placeholder { color: var(--text-tertiary); }
.send { width: 32px; height: 32px; flex: none; display: grid; place-items: center; padding: 0; border: 0; border-radius: var(--radius-sm); background: var(--action-primary); color: var(--text-on-action); cursor: pointer; }
.send svg { width: 16px; height: 16px; }
.send:disabled { background: var(--bg-muted); color: var(--text-disabled); cursor: not-allowed; }
/* stop: white, border.default, radius 4, padding 0 10, gap 6; 10 px square + "Stop" */
.stop { flex: none; display: inline-flex; align-items: center; gap: 6px; height: 32px; padding: 0 10px; font: inherit; font-weight: var(--font-weight-semibold); color: var(--text-primary); background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-sm); cursor: pointer; }
.stop-sq { width: 10px; height: 10px; border-radius: 2px; background: var(--text-primary); }
</style>
