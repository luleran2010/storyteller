<script setup lang="ts">
// Trace list (plan 3.4): stored calculation traces with module, headline, period, version, scenario, project, status.
// In a project there are two lists: the traces computed in its scope, and its calculation members (traces computed at
// company level or in another project whose evidence uses the project's documents).
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { FlaskConical } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { Member, TraceRow } from '@/api/types'
import { useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useSession } from '@/stores/session'
import { formatDate, humanize } from '@/lib/format'
import ValueCell from '@/components/ValueCell.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import WhatIfDialog from '@/components/WhatIfDialog.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.calcs }])
const router = useRouter()
const route = useRoute()
const session = useSession()
const { projectId, project } = useScope()
const module = ref(typeof route.query.module === 'string' ? route.query.module : '')
const status = ref(typeof route.query.status === 'string' ? route.query.status : '')
const scenario = ref(typeof route.query.scenario === 'string' ? route.query.scenario : '')
const whatIf = ref(false)

// all traces (company level and every project), narrowed to the project's members below
const query = computed(() => ({ module: module.value, status: status.value, scenario: scenario.value, project: '' }))
const all = useQuery({ queryKey: computed(() => ['calcs', query.value]), queryFn: () => get<TraceRow[]>('/calcs', query.value) })
const members = useQuery({
  queryKey: computed(() => ['members', projectId.value, 'all']), enabled: computed(() => !!projectId.value),
  queryFn: () => get<Member[]>(`/projects/${projectId.value}/members`),
})
const memberIds = computed(() => new Set((members.data.value ?? [])
  .filter(m => m.object_kind === 'trace' && m.origin !== 'excluded' && m.origin !== 'suggested').map(m => m.object_id)))
const own = (r: TraceRow) => !!projectId.value && r.project === projectId.value
type Section = { key: string; title: string | null; sub: string | null; empty: string | undefined; rows: TraceRow[]; testid: string }
const sections = computed<Section[]>(() => {
  const list = all.data.value ?? []
  if (!projectId.value) return [{ key: 'all', title: null, sub: null, empty: undefined, rows: list, testid: 'calc-table' }]
  return [
    { key: 'own', title: 'Computed in this project', sub: "Traces computed in the project's scope, with its assumptions.",
      empty: 'No traces computed in this project yet.', rows: list.filter(own), testid: 'calc-table' },
    { key: 'members', title: 'Calculation members', sub: "Traces computed at company level or in another project that use this project's documents as evidence.",
      empty: "No other traces use this project's documents.", rows: list.filter(r => !own(r) && memberIds.value.has(r.trace_id)), testid: 'calc-members-table' },
  ]
})
const traces = computed(() => ({
  isLoading: all.isLoading.value || (!!projectId.value && members.isLoading.value),
  error: all.error.value ?? members.error.value,
}))
function retry() { void all.refetch(); if (projectId.value) void members.refetch() }
const modules = computed(() => Object.keys(session.profile?.calc_modules ?? {}))

function headline(r: TraceRow) {
  const [key, h] = Object.entries(r.headline)[0] ?? []
  return h ? { key, ...h, marker: `{{${r.trace_id}::${h.id}}}` } : null
}
function paramText(r: TraceRow) {
  return Object.entries(r.params).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : v}`).join(' · ')
}
function open(r: TraceRow) { router.push({ name: 'calc', params: { id: r.trace_id } }) }
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1>{{ t.nav.calcs }}</h1>
        <div class="sub">{{ projectId ? `Calculations of ${project?.name ?? projectId}: the traces computed in its scope and the traces that use its documents.` : 'All traces, company level and project scope. Select a project to see only its traces.' }}</div>
      </div>
      <button class="btn" :disabled="!session.can('calc')" :title="session.can('calc') ? undefined : t.common.notAllowed" @click="whatIf = true">
        <FlaskConical class="ico" />Run what-if</button>
    </div>
    <div class="toolbar">
      <select v-model="module" class="select" aria-label="Module"><option value="">All modules</option>
        <option v-for="m in modules" :key="m" :value="m">{{ m }}</option></select>
      <select v-model="status" class="select" aria-label="Status"><option value="">Any status</option>
        <option value="current">current</option><option value="stale">stale</option></select>
      <select v-model="scenario" class="select" aria-label="Scenario"><option value="">Any scenario</option>
        <option value="reported">reported</option><option value="what_if">what-if</option></select>
      <span v-if="!projectId" class="caption" data-testid="calc-count">{{ sections[0].rows.length }} traces</span>
    </div>
    <section v-for="sec in sections" :key="sec.key" class="calc-section">
      <div v-if="sec.title" class="sec-head"><h2>{{ sec.title }}</h2><span class="count" :data-testid="`count-${sec.key}`">{{ sec.rows.length }}</span></div>
      <p v-if="sec.sub" class="caption sec-sub">{{ sec.sub }}</p>
    <QueryState :loading="traces.isLoading" :error="traces.error" :empty="!sec.rows.length" :empty-text="sec.empty" @retry="retry">
      <div class="table-wrap">
        <table class="data" :data-testid="sec.testid">
          <thead><tr><th>Module</th><th>Parameters</th><th class="num">Headline</th><th>Period</th><th>Version</th>
            <th>Scenario</th><th>{{ sec.key === 'members' ? 'Computed in' : 'Project' }}</th><th>Status</th><th>Created</th></tr></thead>
          <tbody>
            <tr v-for="r in sec.rows" :key="r.trace_id" class="clickable" tabindex="0" @click="open(r)" @keydown.enter="open(r)">
              <td><RouterLink :to="{ name: 'calc', params: { id: r.trace_id } }" @click.stop>{{ r.module }}</RouterLink></td>
              <td class="params caption">{{ paramText(r) }}</td>
              <td class="num">
                <template v-if="headline(r)">
                  <span class="caption hk">{{ humanize(headline(r)!.key) }}</span>
                  <ValueCell :value="headline(r)!.value" :unit="headline(r)!.unit" :marker="headline(r)!.marker" from="trace list" />
                </template>
              </td>
              <td>{{ r.period ?? '—' }}</td>
              <td class="caption">{{ r.module_version }}</td>
              <td><StatusBadge :status="r.scenario === 'what_if' ? 'what_if' : 'reported'" /></td>
              <td data-testid="trace-scope">
                <ProjectChip v-if="r.project" :id="r.project" /><StatusBadge v-else status="company" /></td>
              <td><StatusBadge :status="r.status" /></td>
              <td class="caption">{{ formatDate(r.created_at, true) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>
    </section>
    <WhatIfDialog v-if="whatIf" :project="projectId" @close="whatIf = false" />
  </div>
</template>

<style scoped>
.ico { width: 16px; height: 16px; }
.params { max-width: 280px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.hk { display: block; }
.calc-section + .calc-section { margin-top: var(--space-6); }
.sec-head { display: flex; align-items: baseline; gap: var(--space-2); }
.sec-head h2 { margin: 0; }
.sec-sub { margin: var(--space-1) 0 var(--space-3); }
</style>
