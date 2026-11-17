<script setup lang="ts">
// Overview (plan 3.1): headline figures are always company level (rule 6) and carry that label in a project scope;
// data health counts and recent activity follow the project scope and link to the filtered lists.
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Building2, ArrowRight } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { NarrativeRow, Overview, TraceRow } from '@/api/types'
import { useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useSession } from '@/stores/session'
import { formatDate, humanize } from '@/lib/format'
import ValueCell from '@/components/ValueCell.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.overview }])
const session = useSession()
const { projectId, project } = useScope()
const scope = computed(() => (projectId.value ? { project: projectId.value } : {}))
const q = useQuery({ queryKey: computed(() => ['overview', projectId.value ?? '']), queryFn: () => get<Overview>('/overview', scope.value) })
// module version and status per headline trace (cards carry trace ids only)
const rows = useQuery({ queryKey: ['calcs', { scenario: 'reported' }], queryFn: () => get<TraceRow[]>('/calcs', { scenario: 'reported' }) })
const rowOf = (id: string) => rows.data.value?.find(r => r.trace_id === id)
const narratives = useQuery({ queryKey: computed(() => ['narratives', projectId.value ?? '']), queryFn: () => get<NarrativeRow[]>('/narratives', scope.value) })
const activity = useQuery({
  queryKey: computed(() => ['audit', { project: projectId.value ?? '', recent: true }]),
  queryFn: () => get<{ id: number; at: string; actor: string; action: string; object_kind: string; object_id: string; project_id: string | null; details: Record<string, unknown> }[]>('/audit', scope.value),
})

const groups = computed(() => {
  const by = new Map<string, Overview['cards']>()
  for (const c of q.data.value?.cards ?? []) by.set(c.module, [...(by.get(c.module) ?? []), c])
  return [...by.entries()].map(([module, cards]) => ({ module, cards }))
})
function params(p: Record<string, unknown>) {
  return Object.entries(p).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : v}`).join(' · ')
}
const HEALTH: [string, string][] = [['conflict', 'Open conflicts'], ['plausibility', 'Plausibility flags'], ['coverage', 'Coverage gaps'],
  ['missing_context', 'Missing context'], ['unsupported_claim', 'Unapproved claims in use']]
const flagged = computed(() => (narratives.data.value ?? []).filter(n => n.flags_open).length)
const outdated = computed(() => (narratives.data.value ?? []).filter(n => n.outdated).length)
const ACTION: Record<string, string> = {
  'fact.override': 'overrode a value', 'fact.override_removed': 'removed an override', 'project_assumption.set': 'set a project assumption',
  'project_assumption.delete': 'removed a project assumption', 'issue.resolve': 'resolved an issue', 'narrative.approve': 'approved a narrative',
  'narrative.plan_edit': 'edited a content plan', 'calc.recompute': 'recomputed calculations', 'project.member_added': 'added a project member',
  'project.member_removed': 'removed a project member', 'project.suggestion_confirmed': 'confirmed a suggested member', 'project.suggestion_rejected': 'rejected a suggested member',
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1>{{ t.nav.overview }}</h1><div class="sub">{{ session.profile?.company }} · reporting year {{ session.profile?.reporting_year }}</div></div>
    </div>

    <section class="block">
      <div class="row head">
        <h2>Headline figures</h2>
        <StatusBadge status="company" data-testid="company-level" />
        <span v-if="projectId" class="caption">Always company level; project assumptions never enter these figures.
          <RouterLink :to="{ name: 'project', params: { id: projectId } }">{{ project?.name ?? projectId }}'s own figures</RouterLink></span>
      </div>
      <QueryState :loading="q.isLoading.value" :error="q.error.value" :empty="!q.data.value?.cards.length" empty-text="No reported calculations yet." @retry="q.refetch()">
        <div v-for="g in groups" :key="g.module" class="module">
          <div class="row mhead"><h3>{{ g.module }}</h3><span class="caption">{{ rowOf(g.cards[0].trace_id)?.module_version ? `version ${rowOf(g.cards[0].trace_id)!.module_version}` : '' }}</span>
            <span class="spacer" /><RouterLink class="caption" :to="{ name: 'calcs', query: { module: g.module, scope: 'all' } }">All {{ g.module }} traces <ArrowRight class="ico" /></RouterLink></div>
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
      <section class="block panel panel-pad">
        <div class="row head"><h2>Data health</h2><ProjectChip v-if="projectId" :id="projectId" /><StatusBadge v-else status="company" label="all projects" /></div>
        <ul class="health">
          <li v-for="[k, label] in HEALTH" :key="k">
            <RouterLink :to="{ name: 'issues', query: { type: k } }" class="row" :data-testid="`health-${k}`">
              <span class="count" :class="{ zero: !q.data.value?.open_issues[k] }">{{ q.data.value?.open_issues[k] ?? 0 }}</span>{{ label }}</RouterLink>
          </li>
          <li><RouterLink :to="{ name: 'calcs', query: { status: 'stale' } }" class="row" data-testid="health-stale">
            <span class="count" :class="{ zero: !q.data.value?.stale_traces }">{{ q.data.value?.stale_traces ?? 0 }}</span>Stale calculations</RouterLink></li>
          <li><RouterLink :to="{ name: 'narratives' }" class="row"><span class="count" :class="{ zero: !flagged }">{{ flagged }}</span>Narratives with open sentence flags</RouterLink></li>
          <li><RouterLink :to="{ name: 'narratives' }" class="row"><span class="count" :class="{ zero: !outdated }">{{ outdated }}</span>Approved narratives now outdated</RouterLink></li>
        </ul>
      </section>
      <section class="block panel panel-pad">
        <div class="row head"><h2>Recent activity</h2><span class="spacer" /><RouterLink class="caption" :to="{ name: 'audit' }">Audit log <ArrowRight class="ico" /></RouterLink></div>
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
.two { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-4); }
@media (max-width: 1100px) { .two { grid-template-columns: 1fr; } }
.health, .activity { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.health a { color: var(--text-primary); gap: var(--space-3); }
.count { min-width: 36px; text-align: right; font-size: var(--font-size-lg); font-weight: 700; color: var(--status-warning-fg); }
.count.zero { color: var(--text-tertiary); font-weight: 400; }
.activity li { border-bottom: 1px solid var(--border-subtle); padding-bottom: var(--space-2); }
.foot { margin-top: var(--space-2); }
</style>
