<script setup lang="ts">
// Overview (plan 3.1). All projects: the project list (plan 3.8) as cards (name and id, kind, period, status,
// members, open issues, assumptions), filtered by kind and status, with New project; a card opens the project's
// overview. Then data health and recent activity. With a project selected the overview is that project's page
// (summary, members, assumptions, rules, activity) with the project's data health in its summary.
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useQueries, useQuery } from '@tanstack/vue-query'
import { ArrowRight, Briefcase } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { Issue, ProjectDetail } from '@/api/types'
import { useProjects, useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useSession } from '@/stores/session'
import { formatDate } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import QueryState from '@/components/QueryState.vue'
import DataHealth from '@/components/DataHealth.vue'
import ProjectView from '@/views/ProjectView.vue'
import NewProjectDialog from '@/components/NewProjectDialog.vue'
import { t } from '@/strings'

const session = useSession()
const router = useRouter()
const { projectId } = useScope()
const company = computed(() => !projectId.value)
// a project's overview sets its own breadcrumb (ProjectView)
useCrumbs(() => (company.value ? [{ label: t.nav.overview }] : []))

const projects = useProjects()
// filter by kind and status (active by default); active projects first, then archived, each by name
const kind = ref('')
const status = ref('active')
const kinds = computed(() => [...new Set((projects.data.value ?? []).map(p => p.kind).filter((k): k is string => !!k))].sort())
const list = computed(() => (projects.data.value ?? [])
  .filter(p => (!kind.value || p.kind === kind.value) && (!status.value || p.status === status.value))
  .sort((a, b) => Number(a.status === 'archived') - Number(b.status === 'archived') || a.name.localeCompare(b.name)))
const details = useQueries({ queries: computed(() => list.value.map(p => ({
  queryKey: ['project', p.id], queryFn: () => get<ProjectDetail>(`/projects/${p.id}`), enabled: company.value }))) })
const issues = useQueries({ queries: computed(() => list.value.map(p => ({
  queryKey: ['issues', { project: p.id, status: 'open' }], queryFn: () => get<Issue[]>('/issues', { project: p.id, status: 'open' }), enabled: company.value }))) })
function members(i: number) { return Object.entries(details.value[i]?.data?.counts ?? {}) }
const plural = (k: string) => (k.endsWith('y') ? `${k.slice(0, -1)}ies` : `${k}s`)
// each member count opens the page that lists that kind in the project's scope; entities are on the Members tab
const KIND_PAGE: Record<string, string> = { document: 'documents', fact: 'facts', trace: 'calcs', issue: 'issues', narrative: 'narratives', conversation: 'chat' }
const memberTo = (kind: string, pid: string) => (KIND_PAGE[kind]
  ? { name: KIND_PAGE[kind], query: { project: pid } }
  : { name: 'overview', query: { project: pid, tab: 'members' } })
function open(id: string) { router.push({ name: 'overview', query: { project: id } }) }
const creating = ref(false)
function created(p: ProjectDetail) { creating.value = false; open(p.id) }

const activity = useQuery({
  queryKey: ['audit', { project: '', recent: true }], enabled: company,
  queryFn: () => get<{ id: number; at: string; actor: string; action: string; object_kind: string; object_id: string; project_id: string | null; details: Record<string, unknown> }[]>('/audit'),
})
const ACTION: Record<string, string> = {
  'fact.override': 'overrode a value', 'fact.override_removed': 'removed an override', 'project_assumption.set': 'set a project assumption',
  'project_assumption.delete': 'removed a project assumption', 'issue.resolve': 'resolved an issue', 'narrative.approve': 'approved a narrative',
  'narrative.plan_edit': 'edited a content plan', 'calc.recompute': 'recomputed calculations', 'project.member_added': 'added a project member',
  'project.member_removed': 'removed a project member', 'project.create': 'created a project', 'project.suggestion_confirmed': 'confirmed a suggested member', 'project.suggestion_rejected': 'rejected a suggested member',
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
        <h2>{{ t.nav.projects }}</h2><span class="count">{{ list.length }}</span>
        <span class="spacer" />
        <button class="btn primary" :disabled="!session.can('project')" :title="session.can('project') ? undefined : t.common.notAllowed"
          data-testid="new-project" @click="creating = true">New project</button>
      </div>
      <div class="toolbar">
        <select v-model="kind" class="select" aria-label="Kind"><option value="">All kinds</option><option v-for="k in kinds" :key="k" :value="k">{{ k.replace(/_/g, ' ') }}</option></select>
        <select v-model="status" class="select" aria-label="Status"><option value="active">Active</option><option value="archived">Archived</option><option value="">All</option></select>
      </div>
      <QueryState :loading="projects.isLoading.value" :error="projects.error.value" :empty="!list.length"
        :empty-text="projects.data.value?.length ? 'No projects match these filters.' : 'No projects defined yet.'" @retry="projects.refetch()">
        <div class="cards">
          <article v-for="(p, i) in list" :key="p.id" class="card panel" :class="{ archived: p.status === 'archived' }"
            data-testid="project-card" @click="open(p.id)">
            <div class="row ctop">
              <Briefcase class="ico brief" aria-hidden="true" />
              <div class="who">
                <RouterLink class="label name" :to="{ name: 'overview', query: { project: p.id } }" @click.stop>{{ p.name }}</RouterLink>
                <div class="caption mono">{{ p.id }}</div>
              </div>
              <StatusBadge :status="p.status" />
            </div>
            <div class="caption"><span class="kind">{{ p.kind?.replace(/_/g, ' ') ?? 'project' }}</span>
              · {{ p.period_from ? `${formatDate(p.period_from)} – ${formatDate(p.period_to)}` : 'no period' }}</div>
            <dl class="figs">
              <div><dt class="caption">Open issues</dt><dd>
                <RouterLink v-if="issues[i]?.data" :to="{ name: 'issues', query: { project: p.id } }" @click.stop>{{ issues[i].data!.length }}</RouterLink>
                <span v-else class="caption">…</span></dd></div>
              <!-- <div><dt class="caption">Assumptions</dt><dd>
                <span v-if="details[i]?.data" data-testid="card-assumptions">{{ details[i].data!.assumptions.length }}</span>
                <span v-else class="caption">…</span></dd></div> -->
            </dl>
            <!-- <div class="members caption">
              <span class="caption">Members</span>
              <RouterLink v-for="[k, n] in members(i)" :key="k" :to="memberTo(k, p.id)" :data-kind="k" @click.stop>{{ n }} {{ n === 1 ? k : plural(k) }}</RouterLink>
              <span v-if="details[i]?.data && !members(i).length">none yet</span>
            </div> -->
          </article>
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
    <NewProjectDialog v-if="creating" @close="creating = false" @created="created" />
  </div>
</template>

<style scoped>
.ico { width: 14px; height: 14px; vertical-align: -2px; }
.block { margin-bottom: var(--space-6); }
.head { gap: var(--space-3); margin-bottom: var(--space-3); }
.toolbar { display: flex; flex-wrap: wrap; gap: var(--space-2); margin-bottom: var(--space-3); }
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: var(--space-3); }
.card { padding: var(--space-3) var(--space-4); display: flex; flex-direction: column; gap: var(--space-2); cursor: pointer; }
.card:hover { background: var(--bg-muted); }
.card.archived { opacity: .75; }
.ctop { gap: var(--space-2); flex-wrap: nowrap; align-items: flex-start; }
.brief { width: 16px; height: 16px; flex: none; margin-top: 2px; color: var(--status-info-fg); }
.who { flex: 1; min-width: 0; }
.name { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-primary); }
.kind { text-transform: capitalize; }
.figs { display: flex; gap: var(--space-6); margin: 0; }
.figs dd { margin: 0; font-size: var(--font-size-lg); font-weight: var(--font-weight-semibold); }
.members { display: flex; flex-wrap: wrap; gap: 0 var(--space-3); }
.members a { color: var(--text-secondary); }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-4); align-items: start; }
@media (max-width: 1100px) { .two { grid-template-columns: 1fr; } }
.activity { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.activity li { border-bottom: 1px solid var(--border-subtle); padding-bottom: var(--space-2); }
</style>
