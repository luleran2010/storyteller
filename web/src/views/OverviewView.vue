<script setup lang="ts">
// Overview (plan 3.1). All projects: company-level headline figures (rule 6), data health and recent activity.
// With a project selected the overview is that project's page (summary with its own figures next to the
// company-level ones, members, assumptions, rules, activity) with the project's data health in its summary.
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Building2, ArrowRight } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { Overview, TraceRow } from '@/api/types'
import { useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useSession } from '@/stores/session'
import { formatDate, humanize } from '@/lib/format'
import ValueCell from '@/components/ValueCell.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import QueryState from '@/components/QueryState.vue'
import DataHealth from '@/components/DataHealth.vue'
import ProjectView from '@/views/ProjectView.vue'
import { t } from '@/strings'

const session = useSession()
const { projectId } = useScope()
const company = computed(() => !projectId.value)
// a project's overview sets its own breadcrumb (ProjectView)
useCrumbs(() => (company.value ? [{ label: t.nav.overview }] : []))
const q = useQuery({ queryKey: ['overview', ''], queryFn: () => get<Overview>('/overview'), enabled: company })
// module version and status per headline trace (cards carry trace ids only)
const rows = useQuery({ queryKey: ['calcs', { scenario: 'reported' }], queryFn: () => get<TraceRow[]>('/calcs', { scenario: 'reported' }), enabled: company })
const rowOf = (id: string) => rows.data.value?.find(r => r.trace_id === id)
const activity = useQuery({
  queryKey: ['audit', { project: '', recent: true }], enabled: company,
  queryFn: () => get<{ id: number; at: string; actor: string; action: string; object_kind: string; object_id: string; project_id: string | null; details: Record<string, unknown> }[]>('/audit'),
})

const groups = computed(() => {
  const by = new Map<string, Overview['cards']>()
  for (const c of q.data.value?.cards ?? []) by.set(c.module, [...(by.get(c.module) ?? []), c])
  return [...by.entries()].map(([module, cards]) => ({ module, cards }))
})
function params(p: Record<string, unknown>) {
  return Object.entries(p).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : v}`).join(' · ')
}
const ACTION: Record<string, string> = {
  'fact.override': 'overrode a value', 'fact.override_removed': 'removed an override', 'project_assumption.set': 'set a project assumption',
  'project_assumption.delete': 'removed a project assumption', 'issue.resolve': 'resolved an issue', 'narrative.approve': 'approved a narrative',
  'narrative.plan_edit': 'edited a content plan', 'calc.recompute': 'recomputed calculations', 'project.member_added': 'added a project member',
  'project.member_removed': 'removed a project member', 'project.suggestion_confirmed': 'confirmed a suggested member', 'project.suggestion_rejected': 'rejected a suggested member',
}
</script>

<template>
  <!-- a project's overview: the project page with its data health -->
  <ProjectView v-if="projectId" :key="projectId" :project-id="projectId" />

  <div v-else class="page">
    <div class="title-row">
      <h1>{{ t.nav.overview }}</h1>
      <span class="count">{{ session.profile?.company }} · reporting year {{ session.profile?.reporting_year }}</span>
    </div>

    <section class="block">
      <div class="row head">
        <h2>Headline figures</h2>
        <StatusBadge status="company" data-testid="company-level" />
      </div>
      <QueryState :loading="q.isLoading.value" :error="q.error.value" :empty="!q.data.value?.cards.length" empty-text="No reported calculations yet." @retry="q.refetch()">
        <div v-for="g in groups" :key="g.module" class="module">
          <div class="row mhead"><h3>{{ g.module }}</h3><span class="caption">{{ rowOf(g.cards[0].trace_id)?.module_version ? `version ${rowOf(g.cards[0].trace_id)!.module_version}` : '' }}</span>
            <span class="spacer" /><RouterLink class="caption" :to="{ name: 'calcs', query: { module: g.module } }">All {{ g.module }} traces <ArrowRight class="ico" /></RouterLink></div>
          <div class="cards">
            <div v-for="c in g.cards" :key="c.trace_id" class="card panel" data-testid="headline-card">
              <div class="row ctop"><RouterLink class="caption params" :to="{ name: 'calc', params: { id: c.trace_id } }">{{ params(c.params) || c.module }}</RouterLink>
                <StatusBadge v-if="rowOf(c.trace_id)?.status === 'stale'" status="stale" /></div>
              <div v-for="(h, k) in c.headline" :key="k" class="hv">
                <span class="caption">{{ humanize(String(k)) }}</span>
                <ValueCell :value="h.value" :unit="h.unit" :marker="`{{${c.trace_id}::${h.id}}}`" from="overview" :status="rowOf(c.trace_id)?.status === 'stale' ? 'stale' : null" />
              </div>
            </div>
          </div>
        </div>
      </QueryState>
    </section>

    <div class="two">
      <DataHealth />
      <section class="block panel panel-pad">
        <div class="row head"><span class="card-title">Recent activity</span><span class="spacer" /><RouterLink class="caption" :to="{ name: 'audit' }">Audit log <ArrowRight class="ico" /></RouterLink></div>
        <QueryState :loading="activity.isLoading.value" :error="activity.error.value" :empty="!activity.data.value?.length" empty-text="No recorded decisions yet.">
          <ul class="activity">
            <li v-for="e in activity.data.value?.slice(0, 8)" :key="e.id">
              <span class="label">{{ e.actor }}</span> {{ ACTION[e.action] ?? e.action }}
              <span class="mono caption">{{ e.object_id.length > 48 ? e.object_id.slice(0, 48) + '…' : e.object_id }}</span>
              <div class="caption">{{ formatDate(e.at, true) }}<template v-if="e.details.reason || e.details.resolution"> · “{{ e.details.reason ?? e.details.resolution }}”</template></div>
            </li>
          </ul>
        </QueryState>
      </section>
    </div>
    <p class="caption foot"><Building2 class="ico" /> Quarter view and trends need per-quarter figures, which the API does not provide yet.</p>
  </div>
</template>

<style scoped>
.ico { width: 14px; height: 14px; vertical-align: -2px; }
.block { margin-bottom: var(--space-6); }
.head { gap: var(--space-3); margin-bottom: var(--space-3); }
.module { margin-bottom: var(--space-4); }
.mhead { gap: var(--space-2); margin-bottom: var(--space-2); }
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: var(--space-3); }
.card { padding: var(--space-3) var(--space-4); display: flex; flex-direction: column; gap: var(--space-1); }
.ctop { justify-content: space-between; flex-wrap: nowrap; }
.params { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.hv { display: flex; justify-content: space-between; gap: var(--space-2); align-items: baseline; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-4); align-items: start; }
@media (max-width: 1100px) { .two { grid-template-columns: 1fr; } }
.activity { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.activity li { border-bottom: 1px solid var(--border-subtle); padding-bottom: var(--space-2); }
.foot { margin-top: var(--space-2); }
</style>
