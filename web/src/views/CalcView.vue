<script setup lang="ts">
// Trace view (plan 3.4): explanation, graph, inputs and compare tabs, exports, what-if and "ask in chat".
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { MessageCircle, Download, FlaskConical, ExternalLink, FileText } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { TraceDetail, TraceRow } from '@/api/types'
import { useCrumbs } from '@/composables/useCrumbs'
import { useEvidence } from '@/composables/useEvidence'
import { useSession } from '@/stores/session'
import { basename, formatDate, humanize } from '@/lib/format'
import TraceTree, { type Step } from '@/components/TraceTree.vue'
import ValueCell from '@/components/ValueCell.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import QualifierList from '@/components/QualifierList.vue'
import QueryState from '@/components/QueryState.vue'
import WhatIfDialog from '@/components/WhatIfDialog.vue'
import { t } from '@/strings'

const route = useRoute()
const router = useRouter()
const session = useSession()
const ev = useEvidence()
const id = computed(() => String(route.params.id))
const tab = computed(() => (typeof route.query.tab === 'string' ? route.query.tab : 'explanation'))
function setTab(name: string) { router.replace({ query: { ...route.query, tab: name } }) }

const q = useQuery({ queryKey: computed(() => ['calc', id.value]), queryFn: () => get<TraceDetail>(`/calcs/${id.value}`) })
const row = computed(() => q.data.value)
const steps = computed(() => (row.value?.trace.steps ?? {}) as Record<string, Step>)
const frame = computed(() => (row.value?.trace.qualifiers ?? {}) as Record<string, string>)
const headlines = computed(() => Object.entries(row.value?.headline ?? {}).map(([k, h]) => ({ key: k, ...h })))
const stale = computed(() => row.value?.status === 'stale')
useCrumbs(() => [{ label: t.nav.calcs, to: { name: 'calcs' } }, { label: row.value ? `${row.value.module} · ${id.value.split(':')[1] ?? ''}` : id.value }])

// inputs (plan 3.4 Inputs tab): every input step with its evidence; inputs from project assumptions are badged
const inputs = computed(() => Object.values(steps.value).filter(s => ['input', 'factor', 'constant'].includes(s.kind)))
const factOf = (s: Step) => (s.notes ?? []).map(n => /^fact (.+)$/.exec(n)?.[1]).find(Boolean) ?? null
const projectFacts = computed(() => new Map((row.value?.inputs ?? [])
  .filter(i => i.fact_project_id).map(i => [String(i.fact_key), String(i.fact_project_id)])))
const projectKeys = computed(() => new Set(projectFacts.value.keys()))
const companyValues = useQuery({
  queryKey: computed(() => ['company-facts', [...projectKeys.value]]),
  enabled: computed(() => tab.value === 'inputs' && projectKeys.value.size > 0),
  queryFn: async () => Object.fromEntries(await Promise.all([...projectKeys.value].map(async k => {
    try { return [k, await get<{ value: string; unit: string | null }>(`/facts/${k}`)] } catch { return [k, null] }
  }))),
})

// compare (plan 3.4 Compare tab): another trace of the same module; changes come from the API
const others = useQuery({
  queryKey: computed(() => ['calcs', { module: row.value?.module, all: true }]),
  enabled: computed(() => !!row.value && tab.value === 'compare'),
  queryFn: async () => {
    const company = await get<TraceRow[]>('/calcs', { module: row.value!.module })
    const scoped = row.value!.project ? await get<TraceRow[]>('/calcs', { module: row.value!.module, project: row.value!.project }) : []
    return [...company, ...scoped].filter(r => r.trace_id !== id.value)
  },
})
const other = ref('')
const compare = useQuery({
  queryKey: computed(() => ['compare', other.value, id.value]),
  enabled: computed(() => !!other.value),
  queryFn: () => get<{ a: string; b: string; steps: { step_id: string; label?: string; change?: string; unit?: string; qualifiers?: Record<string, string>; marker?: string; error?: string }[] }>(
    '/calcs/compare', { a: other.value, b: id.value }),
})
const otherRow = computed(() => others.data.value?.find(r => r.trace_id === other.value))
function traceLabel(r: TraceRow) {
  const p = Object.values(r.params).map(v => (Array.isArray(v) ? v.join('+') : String(v))).join(', ')
  return `${r.module} ${r.module_version} (${p}) · ${r.scenario}${r.project ? ` · ${r.project}` : ' · company level'} · ${r.trace_id.split(':')[1]}`
}

// exports (plan 3.4): trace JSON, HTML graph, CSV of steps with qualifier columns
function download(name: string, type: string, content: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([content], { type }))
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
const fileBase = computed(() => id.value.replace(':', '_'))
function exportJson() { download(`${fileBase.value}.json`, 'application/json', JSON.stringify(row.value?.trace, null, 2)) }
function exportCsv() {
  const quals = ['period', 'method', 'scope', 'basis', 'entity', 'project']
  const cols = ['id', 'label', 'value', 'unit', 'kind', 'formula', 'reference', 'sources', ...quals]
  const esc = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""')}"`
  const lines = [cols.join(',')]
  for (const s of Object.values(steps.value)) {
    const q = { ...frame.value, ...(s.qualifiers ?? {}) }
    lines.push([s.id, s.label, s.value, s.unit, s.kind, s.formula, s.legal_ref, (s.evidence ?? []).map(e => e.source).join('; '),
      ...quals.map(k => q[k])].map(esc).join(','))
  }
  download(`${fileBase.value}_steps.csv`, 'text/csv', lines.join('\n'))
}

const whatIf = ref(false)
function askInChat() {
  router.push({ name: 'chat', query: { focus: `trace:${id.value}`, ...(typeof route.query.project === 'string' ? { project: route.query.project } : {}) } })
}
</script>

<template>
  <div class="page">
    <QueryState :loading="q.isLoading.value" :error="q.error.value" @retry="q.refetch()">
      <template v-if="row">
        <div class="page-header">
          <div>
            <h1>{{ row.module }}</h1>
            <div class="row sub">
              <StatusBadge :status="row.status" />
              <StatusBadge :status="row.scenario === 'what_if' ? 'what_if' : 'reported'" />
              <ProjectChip v-if="row.project" :id="row.project" link /><StatusBadge v-else status="company" />
              <span class="caption">version {{ row.module_version }} · {{ formatDate(row.created_at, true) }} · <span class="mono">{{ row.trace_id }}</span></span>
            </div>
          </div>
          <div class="row">
            <button class="btn" @click="askInChat"><MessageCircle class="ico" />Ask about this calculation</button>
            <button class="btn" :disabled="!session.can('calc')" @click="whatIf = true"><FlaskConical class="ico" />What-if</button>
          </div>
        </div>

        <div v-if="stale" class="banner tone-warning" role="status">An input of this calculation changed after it was computed. The values below are stale until it is recomputed.</div>

        <div class="cards">
          <div v-for="h in headlines" :key="h.key" class="card panel">
            <div class="caption">{{ humanize(h.key) }}</div>
            <ValueCell :value="h.value" :unit="h.unit" :marker="`{{${row.trace_id}::${h.id}}}`" size="lg" from="trace headline" :status="stale ? 'stale' : null" />
          </div>
          <div class="card panel frame"><div class="caption">Frame</div><QualifierList :qualifiers="frame" :project-label="row.project ?? undefined" /></div>
        </div>

        <div class="tabs" role="tablist">
          <button v-for="tb in ['explanation', 'graph', 'inputs', 'compare']" :key="tb" role="tab" :aria-selected="tab === tb" @click="setTab(tb)">{{ humanize(tb) }}</button>
          <span class="spacer" />
          <button class="btn link sm" @click="exportJson"><Download class="ico" />JSON</button>
          <button class="btn link sm" @click="exportCsv"><Download class="ico" />CSV of steps</button>
          <a class="btn link sm" :href="`/api/calcs/${row.trace_id}/graph`" target="_blank" rel="noopener"><ExternalLink class="ico" />HTML graph</a>
        </div>

        <ul v-if="tab === 'explanation'" class="tree panel panel-pad" data-testid="trace-tree">
          <TraceTree v-for="h in headlines" :key="h.id" :trace-id="row.trace_id" :steps="steps" :step-id="h.id" :project-keys="projectKeys" :stale="stale" />
        </ul>

        <div v-else-if="tab === 'graph'" class="graph panel">
          <iframe :src="`/api/calcs/${row.trace_id}/graph`" title="Trace graph" sandbox="allow-scripts" />
        </div>

        <div v-else-if="tab === 'inputs'" class="table-wrap">
          <table class="data">
            <thead><tr><th>Input</th><th class="num">Value</th><th>Kind</th><th>Basis</th><th>Evidence</th><th>Rejected alternatives</th></tr></thead>
            <tbody>
              <tr v-for="s in inputs" :key="s.id">
                <td>{{ s.label }}<div class="caption mono">{{ factOf(s) ?? s.id }}</div></td>
                <td class="num"><ValueCell :value="s.value" :unit="s.unit" :marker="`{{${row.trace_id}::${s.id}}}`" from="trace inputs" />
                  <template v-if="factOf(s) && projectFacts.has(factOf(s)!)">
                    <div><StatusBadge status="project_assumption" /></div>
                    <div v-if="companyValues.data.value?.[factOf(s)!]" class="caption">company level:
                      <ValueCell :value="companyValues.data.value[factOf(s)!]!.value" :unit="companyValues.data.value[factOf(s)!]!.unit" :marker="`{{fact:${factOf(s)}}}`" /></div>
                  </template>
                </td>
                <td class="caption">{{ s.kind }}</td>
                <td class="caption">{{ s.qualifiers?.basis ?? '—' }}</td>
                <td>
                  <div v-for="(e, i) in s.evidence ?? []" :key="i" class="row ev-row">
                    <button class="btn link sm" @click="ev.open(`[${e.source}${e.locator ? `#${e.locator}` : ''}]`, 'trace inputs')"><FileText class="ico" />{{ basename(e.source) }}</button>
                    <StatusBadge :status="e.status ?? 'unknown'" />
                  </div>
                  <span v-if="!(s.evidence ?? []).length" class="caption">—</span>
                </td>
                <td>
                  <div v-for="(a, i) in (s.alternatives ?? []) as { value: string; unit: string; reason: string; evidence?: { status?: string } }[]" :key="i" class="caption alt">
                    <span :class="{ struck: a.evidence?.status === 'superseded' }">{{ a.value }} {{ a.unit }}</span> — {{ a.reason }}
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-else-if="tab === 'compare'" class="stack">
          <label class="field cmp"><span>Compare with another trace of {{ row.module }}</span>
            <select v-model="other" class="select" data-testid="compare-select"><option value="" disabled>Choose a trace…</option>
              <option v-for="r in others.data.value ?? []" :key="r.trace_id" :value="r.trace_id">{{ traceLabel(r) }}</option></select></label>
          <QueryState v-if="other" :loading="compare.isLoading.value" :error="compare.error.value">
            <div class="table-wrap">
              <table class="data">
                <thead><tr><th>Step</th><th class="num">{{ otherRow ? 'Other trace' : 'A' }}</th><th class="num">This trace</th><th class="num">Change</th><th>Frame differences</th></tr></thead>
                <tbody>
                  <tr v-for="s in compare.data.value?.steps ?? []" :key="s.step_id">
                    <td>{{ s.label ?? s.step_id }}</td>
                    <td class="num"><ValueCell v-if="steps[s.step_id] && otherRow" :value="Object.values(otherRow.headline).find(h => h.id === s.step_id)?.value" :unit="steps[s.step_id].unit" :marker="`{{${other}::${s.step_id}}}`" /></td>
                    <td class="num"><ValueCell v-if="steps[s.step_id]" :value="steps[s.step_id].value" :unit="steps[s.step_id].unit" :marker="`{{${row.trace_id}::${s.step_id}}}`" /></td>
                    <td class="num"><ValueCell v-if="!s.error" :value="s.change" :unit="s.unit" :marker="s.marker" from="trace comparison" /><span v-else class="caption">{{ s.error }}</span></td>
                    <td class="caption">
                      <span v-for="(v, k) in s.qualifiers ?? {}" v-show="String(v).includes('->')" :key="k" class="diff">{{ k }}: {{ v }}</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </QueryState>
        </div>
      </template>
    </QueryState>
    <WhatIfDialog v-if="whatIf && row" :project="row.project" :module="row.module" :params="row.params" @close="whatIf = false" />
  </div>
</template>

<style scoped>
.ico { width: 16px; height: 16px; flex: none; }
.sub { margin-top: var(--space-2); }
.banner { padding: var(--space-2) var(--space-3); border: 1px solid; border-radius: var(--radius-md); margin-bottom: var(--space-4); }
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: var(--space-3); margin-bottom: var(--space-6); }
.card { padding: var(--space-3) var(--space-4); display: flex; flex-direction: column; gap: var(--space-1); }
.frame { grid-column: span 2; }
.tabs { align-items: center; }
.tree { margin: 0; padding-left: var(--space-3); }
.graph { height: 640px; overflow: hidden; }
.graph iframe { width: 100%; height: 100%; border: 0; background: white; }
.ev-row { gap: 4px; }
.ev-row .btn { height: auto; padding: 0; }
.struck { text-decoration: line-through; }
.alt + .alt { margin-top: 2px; }
.cmp { max-width: 720px; }
.diff { display: inline-block; margin-right: var(--space-2); color: var(--status-warning-fg); }
</style>
