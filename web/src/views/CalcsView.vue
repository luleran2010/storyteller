<script setup lang="ts">
// Trace list (plan 3.4): stored calculation traces with module, headline, period, version, scenario, project, status.
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { FlaskConical } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { TraceRow } from '@/api/types'
import { useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useUrlFilters, useUrlAction } from '@/composables/useUrlFilters'
import { useSession } from '@/stores/session'
import { formatDate, humanize } from '@/lib/format'
import ValueCell from '@/components/ValueCell.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import WhatIfDialog from '@/components/WhatIfDialog.vue'
import Term from '@/components/Term.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.calcs }])
const router = useRouter()
const route = useRoute()
const session = useSession()
const { projectId, project } = useScope()
const filters = useUrlFilters()
const module = filters.text('module')
const status = filters.text('status')
const scenario = filters.text('scenario')
const whatIf = ref(false)
useUrlAction('run', () => { if (session.can('calc')) whatIf.value = true })

const query = computed(() => ({ module: module.value, status: status.value, scenario: scenario.value, project: projectId.value ?? '' }))
const traces = useQuery({ queryKey: computed(() => ['calcs', query.value]), queryFn: () => get<TraceRow[]>('/calcs', query.value) })
// traces a recompute replaced stay stored (texts written before cite them) but are hidden unless asked for
const showReplaced = filters.flag('replaced')
const replacedCount = computed(() => (traces.data.value ?? []).filter(r => r.superseded_by).length)
const rows = computed(() => (traces.data.value ?? []).filter(r => showReplaced.value || !r.superseded_by))
const modules = computed(() => Object.keys(session.profile?.calc_modules ?? {}))

function headline(r: TraceRow) {
  const [key, h] = Object.entries(r.headline)[0] ?? []
  return h ? { key, ...h, marker: `{{${r.trace_id}::${h.id}}}` } : null
}
/** one line per parameter (key, value) */
function paramList(r: TraceRow): [string, string][] {
  return Object.entries(r.params).map(([k, v]) => [k, Array.isArray(v) ? v.join(', ') : String(v)])
}
const filtered = computed(() => !!(module.value || status.value || scenario.value))
const emptyState = computed(() => filtered.value
  ? { text: 'No calculation matches these filters.', hint: replacedCount.value ? 'Clear a filter, or show the replaced traces.' : 'Clear a filter to see more traces.' }
  : projectId.value
    ? { text: 'No calculations in this project’s scope yet.', hint: 'Run one with this project selected: it uses only the documents that belong to the project.' }
    : { text: 'No calculations yet.', hint: 'Run a calculation to compute a figure from the facts. Every result is stored as a trace you can open and check.' })
function open(r: TraceRow) { router.push({ name: 'calc', params: { id: r.trace_id } }) }
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1>{{ t.nav.calcs }}</h1>
        <div v-if="projectId" class="sub"><Term name="trace">Traces</Term> computed in the scope of {{ project?.name ?? projectId }}.</div>
        <div v-else class="sub">All <Term name="trace">traces</Term>, <Term name="company level" /> and <Term name="project scope" />. Select a project to see only its traces.</div>
      </div>
      <button class="btn" :disabled="!session.can('calc')" :title="session.can('calc') ? undefined : session.whyNot('calc', 'run calculations')" @click="whatIf = true">
        <FlaskConical class="ico" />Run calculation</button>
    </div>
    <div class="toolbar">
      <select v-model="module" class="select" aria-label="Module"><option value="">All modules</option>
        <option v-for="m in modules" :key="m" :value="m">{{ m }}</option></select>
      <select v-model="status" class="select" aria-label="Status"><option value="">Any status</option>
        <option value="current">current</option><option value="stale">stale</option></select>
      <select v-model="scenario" class="select" aria-label="Scenario"><option value="">Any scenario</option>
        <option value="reported">reported</option><option value="what_if">what-if</option></select>
      <span class="caption">{{ rows.length }} trace{{ rows.length === 1 ? '' : 's' }}</span>
      <label v-if="replacedCount" class="caption replaced-toggle" title="Older traces a recompute replaced; kept because texts written before the recompute cite them">
        <input v-model="showReplaced" type="checkbox" data-testid="show-replaced"> show {{ replacedCount }} replaced</label>
    </div>
    <QueryState :loading="traces.isLoading.value" :error="traces.error.value" :empty="!rows.length" @retry="traces.refetch()"
      :empty-text="emptyState.text" :empty-hint="emptyState.hint">
      <template v-if="!filtered && session.can('calc')" #empty-action>
        <button class="btn primary" @click="whatIf = true"><FlaskConical class="ico" />Run calculation</button>
      </template>
      <div class="table-wrap">
        <table class="data" data-testid="calc-table">
          <thead><tr><th>Calculation</th><th class="num">Headline</th><th>Period</th><th>Version</th>
            <th>Scenario</th><th v-if="!projectId">Project</th><th>Status</th><th>Created</th></tr></thead>
          <tbody>
            <tr v-for="r in rows" :key="r.trace_id" class="clickable" tabindex="0" @click="open(r)" @keydown.enter="open(r)">
              <!-- no Module column: the trace id names the module and tells apart traces with the same parameters, and it
                   is the row's link; then one parameter per line -->
              <td class="params caption"><RouterLink class="mono tid" data-testid="trace-id" :to="{ name: 'calc', params: { id: r.trace_id } }" @click.stop>{{ r.trace_id }}</RouterLink>
                <div v-for="[k, v] in paramList(r)" :key="k" class="param"><span class="pk">{{ k }}:</span> {{ v }}</div></td>
              <td class="num">
                <template v-if="headline(r)">
                  <span class="caption hk">{{ humanize(headline(r)!.key) }}</span>
                  <ValueCell :value="headline(r)!.value" :unit="headline(r)!.unit" :marker="headline(r)!.marker" from="trace list" />
                </template>
              </td>
              <td>{{ r.period ?? '—' }}</td>
              <td class="caption">{{ r.module_version }}</td>
              <td><StatusBadge :status="r.scenario === 'what_if' ? 'what_if' : 'reported'" /></td>
              <!-- in a project every trace is computed in its scope, so the project column is shown for all projects only -->
              <td v-if="!projectId"><ProjectChip v-if="r.project" :id="r.project" /><StatusBadge v-else status="company" /></td>
              <td><StatusBadge :status="r.status" />
                <RouterLink v-if="r.superseded_by" class="caption replaced" :to="{ name: 'calc', params: { id: r.superseded_by } }" data-testid="replaced-by" @click.stop>replaced</RouterLink></td>
              <td class="caption">{{ formatDate(r.created_at, true) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>
    <WhatIfDialog v-if="whatIf" :project="projectId" @close="whatIf = false" />
  </div>
</template>

<style scoped>
.ico { width: 16px; height: 16px; }
.params { max-width: 280px; vertical-align: top; }
.params .tid { display: block; color: var(--text-link); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.params .param { overflow-wrap: anywhere; }
.params .pk { color: var(--text-tertiary); }
.hk { display: block; }
.replaced { margin-left: 6px; }
.replaced-toggle { display: inline-flex; align-items: center; gap: 4px; cursor: pointer; }
</style>
