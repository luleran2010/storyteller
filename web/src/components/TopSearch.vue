<script setup lang="ts">
// Top bar search box (ST / TopBar "search"), also a quick switcher: Ctrl+K or / focuses it (AppShell).
// Empty: recently opened items and the pages. Typed: matching pages and actions first, then documents, entities and
// calculations. The API has no global search endpoint (README, Known gaps), so this matches client-side against the
// cached document, calculation and entity lists and opens the chosen item. Nothing is computed or invented here.
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import {
  Search, FileText, Calculator, Layers, CornerDownLeft, CircleHelp, History, FilePenLine, MessageSquare, Briefcase, Compass,
} from 'lucide-vue-next'
import { get } from '@/api/client'
import type { Document, TraceRow } from '@/api/types'
import { docPath } from '@/router'
import { GUIDES } from '@/lib/guide'
import { recentItems } from '@/lib/recent'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { t } from '@/strings'

const router = useRouter()
const session = useSession()
const ui = useUi()
const q = ref('')
const open = ref(false)
const active = ref(0)
const input = ref<HTMLInputElement>()
const term = computed(() => q.value.trim().toLowerCase())
const enabled = computed(() => term.value.length >= 2)

const docs = useQuery({ queryKey: ['documents', {}], queryFn: () => get<Document[]>('/documents'), enabled, staleTime: 60_000 })
const calcs = useQuery({ queryKey: ['calcs', {}], queryFn: () => get<TraceRow[]>('/calcs', {}), enabled, staleTime: 60_000 })
const entities = useQuery({
  queryKey: ['entities'], staleTime: 300_000, enabled,
  queryFn: () => get<{ id: string; name: string; type: string; aliases: string[] }[]>('/entities'),
})

type Kind = 'page' | 'action' | 'recent' | 'document' | 'calc' | 'entity'
interface Hit { kind: Kind; icon: unknown; label: string; sub: string; go: () => void }
const GROUP: Record<Kind, string> = { recent: 'Recent', page: 'Go to', action: 'Actions', document: 'Documents', entity: 'Entities', calc: 'Calculations' }

const PAGES = ['overview', 'documents', 'facts', 'issues', 'calcs', 'requests', 'claims', 'narratives', 'chat', 'audit', 'settings']
const pages = computed<Hit[]>(() => PAGES.map(name => ({
  kind: 'page' as const, icon: Compass, label: (t.nav as Record<string, string>)[name] ?? GUIDES[name].title,
  sub: GUIDES[name].purpose, go: () => router.push({ name }),
})))
const actions = computed<Hit[]>(() => ([
  session.can('calc') && { label: 'Run calculation', sub: 'A reported run or a what-if', icon: Calculator, go: () => router.push({ name: 'calcs', query: { run: '1' } }) },
  session.can('narrative') && { label: 'New narrative', sub: 'Write a text from traced figures and approved claims', icon: FilePenLine, go: () => router.push({ name: 'narratives', query: { new: '1' } }) },
  session.can('project') && { label: 'New project', sub: 'Define a project and its members', icon: Briefcase, go: () => router.push({ name: 'overview', query: { new: '1', scope: 'all' } }) },
  session.can('chat') && { label: 'Ask a question', sub: 'Chat, answered with citations', icon: MessageSquare, go: () => router.push({ name: 'chat' }) },
  { label: 'Help for this page', sub: 'What the page is for, the workflow, the glossary', icon: CircleHelp, go: () => ui.openHelp('page') },
] as (false | Omit<Hit, 'kind'>)[]).filter((a): a is Omit<Hit, 'kind'> => !!a).map(a => ({ ...a, kind: 'action' as const })))
const RECENT_ICON = { document: FileText, calc: Calculator, narrative: FilePenLine, chat: MessageSquare, project: Briefcase }
const recents = computed<Hit[]>(() => recentItems.value.map(r => ({
  kind: 'recent' as const, icon: RECENT_ICON[r.kind] ?? History, label: r.label, sub: r.kind === 'calc' ? 'calculation' : r.kind,
  go: () => router.push(r.path),
})))

const hits = computed<Hit[]>(() => {
  const s = term.value
  if (!s) return [...recents.value, ...pages.value]
  const has = (...xs: (string | null | undefined)[]) => xs.some(x => x && x.toLowerCase().includes(s))
  const out: Hit[] = [
    ...pages.value.filter(h => has(h.label)),
    ...actions.value.filter(h => has(h.label, h.sub)),
    ...recents.value.filter(h => has(h.label)),
  ]
  if (s.length < 2) return out
  const data: Hit[] = []
  for (const d of docs.data.value ?? []) {
    if (has(d.title, d.id, d.main_entity)) data.push({ kind: 'document', icon: FileText, label: d.title ?? d.id, sub: d.id, go: () => router.push(docPath(d.id)) })
  }
  for (const e of entities.data.value ?? []) {
    if (has(e.id, e.name, ...e.aliases)) {
      data.push({ kind: 'entity', icon: Layers, label: `${e.id} · ${e.name}`, sub: e.type, go: () => router.push({ name: 'documents', query: { entity: e.id } }) })
    }
  }
  for (const c of calcs.data.value ?? []) {
    if (has(c.module, c.trace_id, c.period, c.scope)) {
      data.push({ kind: 'calc', icon: Calculator, label: `${c.module} · ${c.trace_id.split(':').pop()}`, sub: [c.period, c.scenario].filter(Boolean).join(' · '),
        go: () => router.push({ name: 'calc', params: { id: c.trace_id } }) })
    }
  }
  return [...out, ...data.slice(0, 12)]
})
// a group heading before the first hit of each kind
const heading = (i: number) => (i === 0 || hits.value[i - 1].kind !== hits.value[i].kind ? GROUP[hits.value[i].kind] : null)
const loading = computed(() => enabled.value && (docs.isLoading.value || calcs.isLoading.value || entities.isLoading.value))
watch(q, () => { active.value = 0; open.value = true })

function choose(h: Hit | undefined) {
  if (!h) return
  h.go()
  open.value = false
  q.value = ''
  input.value?.blur()
}
function onKey(e: KeyboardEvent) {
  if (e.key === 'ArrowDown') { open.value = true; active.value = Math.min(active.value + 1, hits.value.length - 1); e.preventDefault() }
  else if (e.key === 'ArrowUp') { active.value = Math.max(active.value - 1, 0); e.preventDefault() }
  else if (e.key === 'Enter') { choose(hits.value[active.value]); e.preventDefault() }
  else if (e.key === 'Escape') { if (open.value) { open.value = false; e.stopPropagation() } else input.value?.blur() }
}
function focus() { input.value?.focus(); input.value?.select() }
defineExpose({ focus })
</script>

<template>
  <div class="top-search" @focusout="(e: FocusEvent) => { if (!(e.currentTarget as HTMLElement).contains(e.relatedTarget as Node)) open = false }">
    <label class="box">
      <Search aria-hidden="true" />
      <input ref="input" v-model="q" type="search" placeholder="Search or jump to…" aria-label="Search documents, entities, traces, pages and actions"
        role="combobox" :aria-expanded="open" aria-controls="top-search-results" autocomplete="off" data-testid="top-search"
        aria-keyshortcuts="Control+K /" @keydown="onKey" @focus="open = true" />
      <kbd class="kbd" aria-hidden="true">Ctrl K</kbd>
    </label>
    <div v-if="open" id="top-search-results" class="results" role="listbox" aria-label="Search results">
      <template v-for="(h, i) in hits" :key="h.kind + h.label + i">
        <div v-if="heading(i)" class="group" role="presentation">{{ heading(i) }}</div>
        <button type="button" role="option" :aria-selected="i === active" class="hit" :data-kind="h.kind"
          @mousedown.prevent @click="choose(h)" @mouseenter="active = i">
          <component :is="h.icon" aria-hidden="true" />
          <span class="txt"><span class="label">{{ h.label }}</span><span class="sub">{{ h.sub }}</span></span>
          <CornerDownLeft v-if="i === active" class="enter" aria-hidden="true" />
        </button>
      </template>
      <div v-if="loading" class="none">Searching…</div>
      <div v-else-if="!hits.length" class="none">Nothing matches “{{ q }}”. Search looks at page names, actions, document titles, entities and calculation modules.</div>
    </div>
  </div>
</template>

<style scoped>
.top-search { position: relative; width: 320px; flex: none; }
/* search 320 × 32: bg.app, border.subtle, radius 4, padding 0 10, gap 8 */
.box {
  display: flex; align-items: center; gap: var(--space-2); height: 32px; padding: 0 6px 0 10px;
  background: var(--bg-app); border: 1px solid var(--border-subtle); border-radius: var(--radius-sm); color: var(--icon-default);
}
.box svg { width: 16px; height: 16px; flex: none; }
.box:focus-within { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: -1px; }
.box:focus-within .kbd { visibility: hidden; }
input { flex: 1; min-width: 0; border: 0; padding: 0; height: 30px; font: inherit; color: var(--text-primary); background: transparent; outline: none; }
input::placeholder { color: var(--text-tertiary); }
input::-webkit-search-cancel-button { display: none; }
.results {
  position: absolute; top: 36px; right: 0; z-index: 60; width: 440px; max-height: min(520px, 70vh); overflow: auto; padding: var(--space-1);
  background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-md); box-shadow: 0 4px 16px rgb(0 0 0 / 0.16);
}
.group { padding: var(--space-2) var(--space-2) 2px; font-size: var(--font-size-xs); font-weight: var(--font-weight-semibold); letter-spacing: 0.04em; text-transform: uppercase; color: var(--text-tertiary); }
.hit {
  display: flex; align-items: center; gap: var(--space-2); width: 100%; min-height: 40px; padding: 4px var(--space-2); text-align: left;
  font: inherit; color: var(--text-primary); background: none; border: 0; border-radius: var(--radius-sm); cursor: pointer;
}
.hit svg { width: 16px; height: 16px; flex: none; color: var(--icon-default); }
.hit .enter { margin-left: auto; color: var(--text-tertiary); width: 14px; height: 14px; }
.hit[aria-selected='true'] { background: var(--bg-selected); }
.txt { display: flex; flex-direction: column; min-width: 0; }
.label, .sub { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.label { font-weight: var(--font-weight-semibold); }
.sub { font-size: var(--font-size-xs); color: var(--text-tertiary); }
.none { padding: var(--space-3); color: var(--text-tertiary); }
</style>
