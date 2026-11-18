<script setup lang="ts">
// Trace view (plan 3.4): explanation, graph, inputs and compare tabs, exports, what-if and "ask in chat".
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { get, post } from '@/api/client'
import type { TraceDetail, TraceRow } from '@/api/types'
import { useCrumbs } from '@/composables/useCrumbs'
import { useEvidence } from '@/composables/useEvidence'
import { useSession } from '@/stores/session'
import { basename, formatDate, formatValue, humanize } from '@/lib/format'
import TraceTable, { type Step } from '@/components/TraceTable.vue'
import Banner from '@/components/Banner.vue'
import TraceGraph from '@/components/TraceGraph.vue'
import { useProjects } from '@/composables/useScope'
import { useUi } from '@/stores/ui'
import ValueCell from '@/components/ValueCell.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import WhatIfDialog from '@/components/WhatIfDialog.vue'
import ChangedInputs from '@/components/ChangedInputs.vue'
import { t } from '@/strings'

const route = useRoute()
const router = useRouter()
const session = useSession()
const ev = useEvidence()
const qc = useQueryClient()
const ui = useUi()
const projects = useProjects()
const id = computed(() => String(route.params.id))
const tab = computed(() => (typeof route.query.tab === 'string' ? route.query.tab : 'explanation'))
function setTab(name: string) { router.replace({ query: { ...route.query, tab: name } }) }

const q = useQuery({ queryKey: computed(() => ['calc', id.value]), queryFn: () => get<TraceDetail>(`/calcs/${id.value}`) })
const row = computed(() => q.data.value)
const steps = computed(() => (row.value?.trace.steps ?? {}) as Record<string, Step>)
const frame = computed(() => (row.value?.trace.qualifiers ?? {}) as Record<string, string>)
const headlines = computed(() => Object.entries(row.value?.headline ?? {}).map(([k, h]) => ({ key: k, ...h })))
const stale = computed(() => row.value?.status === 'stale')
// why it is stale (the API compares each input with the value the trace used); undefined: not known (mock recordings)
const changed = computed(() => (stale.value ? row.value?.changed_inputs : undefined))
const changedStep = computed(() => new Map((changed.value ?? []).filter(c => c.step).map(c => [c.step!, c])))
const showChanges = ref(true)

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

// header (S4a): the human name of the first headline step, " · <project>" in a project scope
const projectName = computed(() => projects.data.value?.find(p => p.id === row.value?.project)?.name ?? row.value?.project ?? null)
const title = computed(() => {
  if (!row.value) return id.value
  const first = headlines.value[0]
  const name = (first && steps.value[first.id]?.label) || humanize(row.value.module)
  return projectName.value ? `${name} · ${projectName.value}` : name
})
const metaLine = computed(() => {
  const r = row.value
  if (!r) return ''
  const f = frame.value
  return [r.module, f.method, f.basis ?? r.scenario, f.period ?? r.period, `run ${formatDate(r.created_at, true)}`].filter(Boolean).join('  ·  ')
})
// project scope: the company-level trace of the same module and parameters, to compare with
const companyTwin = useQuery({
  queryKey: computed(() => ['calcs', { module: row.value?.module }]),
  enabled: computed(() => !!row.value?.project),
  queryFn: () => get<TraceRow[]>('/calcs', { module: row.value!.module }),
  select: (rows: TraceRow[]) => rows.find(r => !r.project && JSON.stringify(r.params) === JSON.stringify(row.value?.params)) ?? null,
})
function openCompany() {
  if (companyTwin.data.value) router.push({ name: 'calc', params: { id: companyTwin.data.value.trace_id }, query: { scope: 'all' } })
}
const recomputing = ref(false)
async function recompute() {
  recomputing.value = true
  try {
    const r = await post<{ recomputed: { old: string; new: string }[]; failed: { old: string; error: string }[] }>('/calcs/recompute', { trace_ids: [id.value] })
    qc.invalidateQueries({ queryKey: ['calcs'] })
    const next = r.recomputed.find(x => x.old === id.value)?.new
    if (next) router.replace({ name: 'calc', params: { id: next }, query: route.query })
    else ui.toast('error', 'Recompute failed', r.failed.map(f => f.error).join('\n'))
  } catch (e) { ui.fail(e) } finally { recomputing.value = false }
}
const exportOpen = ref(false)
useCrumbs(() => [{ label: t.nav.calcs, to: { name: 'calcs' } }, { label: title.value }])
</script>

<template>
  <div class="page">
    <QueryState :loading="q.isLoading.value" :error="q.error.value" @retry="q.refetch()">
      <template v-if="row">
        <!-- trace header: title + status badge, Ask (ghost), What-if, Export -->
        <div class="title-row">
          <h1 class="trace-title">{{ title }}</h1>
          <StatusBadge :status="row.status" />
          <StatusBadge v-if="row.scenario === 'what_if'" status="what_if" />
          <div class="actions">
            <button class="btn ghost" @click="askInChat">Ask about this calculation</button>
            <button class="btn" :disabled="!session.can('calc')" :title="session.can('calc') ? 'Run this calculation again with other parameters (a what-if or a reported run)' : t.common.notAllowed" @click="whatIf = true">Run with other parameters</button>
            <div class="export" @keydown.esc="exportOpen = false">
              <button class="btn" :aria-expanded="exportOpen" data-testid="export" @click="exportOpen = !exportOpen">Export</button>
              <div v-if="exportOpen" class="menu" role="menu" @click="exportOpen = false">
                <button role="menuitem" @click="exportJson">Trace (JSON)</button>
                <button role="menuitem" @click="exportCsv">CSV of steps</button>
                <a role="menuitem" :href="`/api/calcs/${row.trace_id}/graph`" target="_blank" rel="noopener">HTML graph</a>
              </div>
            </div>
          </div>
        </div>
        <!-- trace meta: headline chips · module · method · basis · period · run, scope badge, project chip -->
        <div class="meta-row">
          <ValueCell v-for="h in headlines" :key="h.key" :value="h.value" :unit="h.unit" :marker="`{{${row.trace_id}::${h.id}}}`"
            from="trace headline" :status="stale ? 'stale' : null" :title="humanize(h.key)" />
          <span class="meta-text">{{ metaLine }}</span>
          <span class="spacer" />
          <StatusBadge :status="projectKeys.size ? 'project_assumption' : 'company'" />
          <ProjectChip v-if="row.project" :id="row.project" link />
        </div>

        <Banner v-if="row.project" type="project-scope" action="Open company-level trace" :action-disabled="!companyTwin.data.value" @action="openCompany">
          Project scope: {{ projectName }} · uses {{ projectKeys.size }} project assumption{{ projectKeys.size === 1 ? '' : 's' }}.
          Company-level figures are kept apart; open the company-level trace to compare.
        </Banner>
        <Banner v-if="stale && row.superseded_by" type="stale" action="Open the new trace" data-testid="trace-replaced"
          @action="router.push({ name: 'calc', params: { id: row.superseded_by }, query: route.query })">
          This result was recomputed: a newer trace with the current inputs replaces it. It is kept for comparison and
          for texts that cite it.
        </Banner>
        <Banner v-if="stale && !row.superseded_by" type="stale" :action="recomputing ? 'Recomputing…' : 'Recompute now'" :action-disabled="recomputing || !session.can('calc')"
          data-testid="trace-stale" @action="recompute">
          <template v-if="changed?.length">
            {{ changed.length }} input{{ changed.length === 1 ? '' : 's' }} changed after this was computed: {{ changed.slice(0, 2).map(c => c.label).join(', ') }}{{ changed.length > 2 ? ` and ${changed.length - 2} more` : '' }}.
            <template v-if="changed.every(c => !c.used && !['added', 'removed'].includes(c.what))">No step of this result uses {{ changed.length === 1 ? 'it' : 'them' }}, so recomputing should give the same figures and mark it current.</template>
            <template v-else>This trace still uses the old value{{ changed.length === 1 ? '' : 's' }}; recompute to use the new.</template>
            <button type="button" class="link-btn" :aria-expanded="showChanges" data-testid="toggle-changes" @click="showChanges = !showChanges">{{ showChanges ? 'Hide' : 'Show' }} what changed</button>
          </template>
          <template v-else-if="changed">
            This trace was marked stale, but its inputs match the values it used again (a change was undone). Recompute to mark it current.
          </template>
          <template v-else>An input of this calculation changed after it was computed. This trace still uses the old value; recompute to use the new one.</template>
        </Banner>
        <section v-if="changed?.length && showChanges" class="card changes-card" aria-label="What changed">
          <ChangedInputs :changes="changed" />
        </section>

        <div class="tabs" role="tablist">
          <button v-for="tb in ['explanation', 'graph', 'inputs', 'compare']" :key="tb" role="tab" :aria-selected="tab === tb" @click="setTab(tb)">{{ humanize(tb) }}</button>
        </div>

        <TraceTable v-if="tab === 'explanation'" :trace-id="row.trace_id" :steps="steps" :roots="headlines.map(h => h.id)" :frame="frame"
          :project-keys="projectKeys" :stale="stale" />

        <TraceGraph v-else-if="tab === 'graph'" :trace-id="row.trace_id" :steps="steps" :headline-ids="headlines.map(h => h.id)" :frame="frame"
          :project-keys="projectKeys" :stale="stale" :focus="typeof route.query.step === 'string' ? route.query.step : null" />

        <!-- inputs (S4b): Input · Value · Basis · Evidence · Rejected alternatives -->
        <div v-else-if="tab === 'inputs'" class="table-wrap">
          <p v-if="changed?.some(c => !c.step)" class="caption unshown" data-testid="inputs-not-shown">
            Changed but not among the steps below: {{ changed.filter(c => !c.step).map(c => c.label).join(', ') }}. The calculation read {{ changed.filter(c => !c.step).length === 1 ? 'it' : 'them' }} without using {{ changed.filter(c => !c.step).length === 1 ? 'it' : 'them' }} in this result, or the step that used {{ changed.filter(c => !c.step).length === 1 ? 'it' : 'them' }} could not be identified.
          </p>
          <table class="data">
            <thead><tr><th>Input</th><th>Value</th><th>Basis</th><th>Evidence</th><th>Rejected alternatives</th></tr></thead>
            <tbody>
              <tr v-for="s in inputs" :key="s.id">
                <td>{{ s.label }}</td>
                <td>
                  <ValueCell :value="s.value" :unit="s.unit" :marker="`{{${row.trace_id}::${s.id}}}`" from="trace inputs"
                    :status="factOf(s) && projectFacts.has(factOf(s)!) ? 'project_assumption' : ['assumption', 'estimated'].includes(s.qualifiers?.basis ?? '') ? 'assumption' : null" />
                  <div v-if="changedStep.get(s.id)" class="changed-now" data-testid="input-changed">
                    changed: now {{ changedStep.get(s.id)!.now ? formatValue(changedStep.get(s.id)!.now!.value, changedStep.get(s.id)!.now!.unit) : 'no value' }}
                  </div>
                  <div v-if="factOf(s) && projectFacts.has(factOf(s)!) && companyValues.data.value?.[factOf(s)!]" class="replaces">
                    replaces <ValueCell :value="companyValues.data.value[factOf(s)!]!.value" :unit="companyValues.data.value[factOf(s)!]!.unit"
                      :marker="`{{fact:${factOf(s)}}}`" status="assumption" />
                    <span class="caption">company level</span>
                  </div>
                </td>
                <td class="secondary">{{ factOf(s) && projectFacts.has(factOf(s)!) ? 'project assumption' : s.qualifiers?.basis ?? s.kind }}</td>
                <td>
                  <div v-for="(e, i) in s.evidence ?? []" :key="i" class="ev-row">
                    <button class="btn link sm" @click="ev.open(`[${e.source}${e.locator ? `#${e.locator}` : ''}]`, 'trace inputs')">{{ basename(e.source) }}{{ e.locator ? `, ${e.locator}` : '' }}</button>
                    <StatusBadge v-if="e.status && e.status !== 'current'" :status="e.status" />
                  </div>
                  <span v-if="!(s.evidence ?? []).length" class="secondary">—</span>
                </td>
                <td>
                  <div v-for="(a, i) in (s.alternatives ?? []) as { value: string; unit: string; reason: string; evidence?: { status?: string; source?: string } }[]" :key="i" class="alt">
                    <span :class="{ struck: a.evidence?.status === 'superseded' }">{{ a.value }} {{ a.unit }}</span>
                    <StatusBadge v-if="a.evidence?.status" :status="a.evidence.status" />
                    <span class="caption">{{ a.evidence?.source ? basename(a.evidence.source) : a.reason }}</span>
                  </div>
                  <span v-if="!(s.alternatives ?? []).length" class="secondary">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- compare (S4d): "Compare with" selector; Step · other · this · Change · What differs -->
        <div v-else-if="tab === 'compare'" class="stack">
          <label class="compare-with"><span>Compare with</span>
            <select v-model="other" class="fb-select cmp-select" data-testid="compare-select"><option value="" disabled>Choose a trace…</option>
              <option v-for="r in others.data.value ?? []" :key="r.trace_id" :value="r.trace_id">{{ traceLabel(r) }}</option></select></label>
          <QueryState v-if="other" :loading="compare.isLoading.value" :error="compare.error.value">
            <div class="table-wrap">
              <table class="data">
                <thead><tr><th>Step</th>
                  <th class="num">{{ otherRow?.project ? `${projects.data.value?.find(p => p.id === otherRow!.project)?.name ?? otherRow.project} (project scope)` : 'Company level' }}</th>
                  <th class="num">{{ row.project ? `${projectName} (project scope)` : 'This trace' }}</th>
                  <th class="num">Change</th><th>What differs</th></tr></thead>
                <tbody>
                  <tr v-for="s in compare.data.value?.steps ?? []" :key="s.step_id" :class="{ selected: !!s.change && !/^[+-]?0(\.0+)?\s*%?$/.test(String(s.change)) }">
                    <td>{{ s.label ?? s.step_id }}</td>
                    <td class="num"><ValueCell v-if="steps[s.step_id] && otherRow" :value="Object.values(otherRow.headline).find(h => h.id === s.step_id)?.value" :unit="steps[s.step_id].unit" :marker="`{{${other}::${s.step_id}}}`" /></td>
                    <td class="num"><ValueCell v-if="steps[s.step_id]" :value="steps[s.step_id].value" :unit="steps[s.step_id].unit" :marker="`{{${row.trace_id}::${s.step_id}}}`" /></td>
                    <td class="num"><ValueCell v-if="!s.error" :value="s.change" :unit="s.unit" :marker="s.marker" from="trace comparison" /><span v-else class="caption">{{ s.error }}</span></td>
                    <td class="secondary">
                      <span v-for="(v, k) in s.qualifiers ?? {}" v-show="String(v).includes('->')" :key="k" class="diff">{{ k }}: {{ String(v).replace('->', 'to') }}</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div class="caption">Changes come from the API (GET /api/calcs/compare); the browser never calculates them. Highlighted rows differ.</div>
          </QueryState>
        </div>
      </template>
    </QueryState>
    <WhatIfDialog v-if="whatIf && row" :project="row.project" :module="row.module" :params="row.params" @close="whatIf = false" />
  </div>
</template>

<style scoped>
.trace-title { min-width: min(320px, 100%); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 0 1 auto !important; }
.title-row { flex-wrap: wrap; }
.title-row { margin-bottom: var(--space-3); }
.meta-row { display: flex; align-items: center; gap: var(--space-2); min-height: 20px; margin-bottom: var(--space-3); flex-wrap: wrap; }
.meta-text { color: var(--text-secondary); margin-left: var(--space-2); }
.export { position: relative; }
.menu {
  position: absolute; right: 0; top: 36px; z-index: 30; min-width: 180px; padding: var(--space-1); display: flex; flex-direction: column;
  background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-md); box-shadow: 0 4px 16px rgb(0 0 0 / 0.16);
}
.menu button, .menu a { font: inherit; text-align: left; padding: 0 var(--space-2); height: 32px; line-height: 32px; color: var(--text-primary); background: none; border: 0; border-radius: var(--radius-sm); cursor: pointer; text-decoration: none; }
.menu button:hover, .menu a:hover { background: var(--bg-muted); }
.replaces { display: flex; align-items: center; gap: 6px; margin-top: 4px; color: var(--text-secondary); flex-wrap: wrap; }
.ev-row { display: flex; align-items: center; gap: 4px; }
.ev-row .btn { height: auto; padding: 0; }
.alt { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.struck { text-decoration: line-through; color: var(--text-tertiary); }
.alt + .alt { margin-top: 2px; }
.compare-with { display: flex; align-items: center; gap: var(--space-2); }
.cmp-select { max-width: 560px; }
.diff { display: inline-block; margin-right: var(--space-2); }
.changes-card { padding: var(--space-3) var(--space-4); margin-bottom: var(--space-3); }
.changed-now { font-size: var(--font-size-xs); color: var(--status-warning-fg); margin-top: 2px; }
.unshown { margin: 0 0 var(--space-2); }
.link-btn { font: inherit; color: var(--text-link); background: none; border: 0; padding: 0; margin-left: 0.3em; cursor: pointer; text-decoration: underline; }
</style>
