<script setup lang="ts">
// Top bar search box (ST / TopBar "search"): "Search documents, entities, traces…".
// The API has no global search endpoint (README, Known gaps), so this matches client-side against the cached
// document, calculation and entity lists and opens the chosen item. Nothing is computed or invented here.
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { Search, FileText, Calculator, Layers } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { Document, TraceRow } from '@/api/types'
import { docPath } from '@/router'

const router = useRouter()
const q = ref('')
const open = ref(false)
const active = ref(0)
const enabled = computed(() => q.value.trim().length >= 2)

const docs = useQuery({ queryKey: ['documents', {}], queryFn: () => get<Document[]>('/documents'), enabled, staleTime: 60_000 })
const calcs = useQuery({ queryKey: ['calcs', {}], queryFn: () => get<TraceRow[]>('/calcs', {}), enabled, staleTime: 60_000 })
const entities = useQuery({
  queryKey: ['entities'], staleTime: 300_000, enabled,
  queryFn: () => get<{ id: string; name: string; type: string; aliases: string[] }[]>('/entities'),
})

interface Hit { kind: 'document' | 'calc' | 'entity'; label: string; sub: string; go: () => void }
const hits = computed<Hit[]>(() => {
  const term = q.value.trim().toLowerCase()
  if (term.length < 2) return []
  const has = (...xs: (string | null | undefined)[]) => xs.some(x => x && x.toLowerCase().includes(term))
  const out: Hit[] = []
  for (const d of docs.data.value ?? []) {
    if (has(d.title, d.id, d.main_entity)) out.push({ kind: 'document', label: d.title ?? d.id, sub: d.id, go: () => router.push(docPath(d.id)) })
  }
  for (const e of entities.data.value ?? []) {
    if (has(e.id, e.name, ...e.aliases)) {
      out.push({ kind: 'entity', label: `${e.id} · ${e.name}`, sub: e.type, go: () => router.push({ name: 'documents', query: { entity: e.id } }) })
    }
  }
  for (const c of calcs.data.value ?? []) {
    if (has(c.module, c.trace_id, c.period, c.scope)) {
      out.push({ kind: 'calc', label: `${c.module} · ${c.trace_id.split(':').pop()}`, sub: [c.period, c.scenario].filter(Boolean).join(' · '),
        go: () => router.push({ name: 'calc', params: { id: c.trace_id } }) })
    }
  }
  return out.slice(0, 12)
})
const loading = computed(() => enabled.value && (docs.isLoading.value || calcs.isLoading.value || entities.isLoading.value))
watch(q, () => { active.value = 0; open.value = enabled.value })

function choose(h: Hit | undefined) {
  if (!h) return
  h.go()
  open.value = false
  q.value = ''
}
function onKey(e: KeyboardEvent) {
  if (e.key === 'ArrowDown') { active.value = Math.min(active.value + 1, hits.value.length - 1); e.preventDefault() }
  else if (e.key === 'ArrowUp') { active.value = Math.max(active.value - 1, 0); e.preventDefault() }
  else if (e.key === 'Enter') { choose(hits.value[active.value]); e.preventDefault() }
  else if (e.key === 'Escape') { open.value = false }
}
const ICON = { document: FileText, calc: Calculator, entity: Layers }
</script>

<template>
  <div class="top-search" @focusout="(e: FocusEvent) => { if (!(e.currentTarget as HTMLElement).contains(e.relatedTarget as Node)) open = false }">
    <label class="box">
      <Search aria-hidden="true" />
      <input v-model="q" type="search" placeholder="Search documents, entities, traces…" aria-label="Search documents, entities, traces"
        role="combobox" :aria-expanded="open" aria-controls="top-search-results" autocomplete="off" data-testid="top-search"
        @keydown="onKey" @focus="open = enabled" />
    </label>
    <div v-if="open" id="top-search-results" class="results" role="listbox" aria-label="Search results">
      <div v-if="loading" class="none">Searching…</div>
      <div v-else-if="!hits.length" class="none">No documents, entities or calculations match “{{ q }}”.</div>
      <button v-for="(h, i) in hits" :key="h.kind + h.label" type="button" role="option" :aria-selected="i === active"
        class="hit" @mousedown.prevent @click="choose(h)" @mouseenter="active = i">
        <component :is="ICON[h.kind]" aria-hidden="true" />
        <span class="txt"><span class="label">{{ h.label }}</span><span class="sub">{{ h.sub }}</span></span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.top-search { position: relative; width: 320px; flex: none; }
/* search 320 × 32: bg.app, border.subtle, radius 4, padding 0 10, gap 8 */
.box {
  display: flex; align-items: center; gap: var(--space-2); height: 32px; padding: 0 10px;
  background: var(--bg-app); border: 1px solid var(--border-subtle); border-radius: var(--radius-sm); color: var(--icon-default);
}
.box svg { width: 16px; height: 16px; flex: none; }
.box:focus-within { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: -1px; }
input { flex: 1; min-width: 0; border: 0; padding: 0; height: 30px; font: inherit; color: var(--text-primary); background: transparent; outline: none; }
input::placeholder { color: var(--text-tertiary); }
input::-webkit-search-cancel-button { display: none; }
.results {
  position: absolute; top: 36px; right: 0; z-index: 60; width: 400px; max-height: 420px; overflow: auto; padding: var(--space-1);
  background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-md); box-shadow: 0 4px 16px rgb(0 0 0 / 0.16);
}
.hit {
  display: flex; align-items: center; gap: var(--space-2); width: 100%; min-height: 44px; padding: 0 var(--space-2); text-align: left;
  font: inherit; color: var(--text-primary); background: none; border: 0; border-radius: var(--radius-sm); cursor: pointer;
}
.hit svg { width: 16px; height: 16px; flex: none; color: var(--icon-default); }
.hit[aria-selected='true'] { background: var(--bg-selected); }
.txt { display: flex; flex-direction: column; min-width: 0; }
.label, .sub { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.label { font-weight: var(--font-weight-semibold); }
.sub { font-size: var(--font-size-xs); color: var(--text-tertiary); }
.none { padding: var(--space-3); color: var(--text-tertiary); }
</style>
