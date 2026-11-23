<script setup lang="ts">
// Overview (plan 3.1). All projects: the project list (plan 3.8) as cards (name and id, kind, period, status, and
// what needs attention: open data issues by type and pending claims, at most three, or "good"), filtered by kind and status, with New project; a card opens the project's
// overview. Then data health and recent activity. With a project selected the overview is that project's page
// (summary, members, rules, activity) with the project's data health in its summary.
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useQueries, useQuery } from '@tanstack/vue-query'
import { ArrowRight, Briefcase } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { Claim, Issue, ProjectDetail } from '@/api/types'
import { useProjects, useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useUrlAction } from '@/composables/useUrlFilters'
import { useSession } from '@/stores/session'
import { formatDate, humanize } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import QueryState from '@/components/QueryState.vue'
import DataHealth from '@/components/DataHealth.vue'
import ProjectView from '@/views/ProjectView.vue'
import NewProjectDialog from '@/components/NewProjectDialog.vue'
import GettingStarted from '@/components/GettingStarted.vue'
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
// the claims carry their projects: one request for every card
const claims = useQuery({ queryKey: computed(() => ['claims', '']), queryFn: () => get<Claim[]>('/claims'), enabled: company })
// what needs attention on a card, most pressing first: open data issues by type, then pending claims; at most three
// shown, "good" when there is nothing
const ATTENTION: { key: string; label: string; plural: string }[] = [
  { key: 'conflict', label: 'Conflict', plural: 'Conflicts' },
  { key: 'plausibility', label: 'Implausible value', plural: 'Implausible values' },
  { key: 'unsupported_claim', label: 'Unapproved claim use', plural: 'Unapproved claim uses' },
  { key: 'pending_claim', label: 'Pending claim', plural: 'Pending claims' },
  { key: 'coverage', label: 'Coverage gap', plural: 'Coverage gaps' },
  { key: 'missing_context', label: 'Missing context', plural: 'Missing context' },
  { key: 'expired_source', label: 'Expired source', plural: 'Expired sources' },
]
const MAX_SHOWN = 3
interface Attention { key: string; n: number; label: string; to: Record<string, unknown> }
function attention(i: number, pid: string): Attention[] | null {
  const open = issues.value[i]?.data
  if (!open || !claims.data.value) return null
  const n: Record<string, number> = {}
  for (const x of open) n[x.type] = (n[x.type] ?? 0) + 1
  n.pending_claim = claims.data.value.filter(c => c.status === 'pending' && c.projects?.includes(pid)).length
  const known = new Set(ATTENTION.map(a => a.key))
  const order = [...ATTENTION, ...Object.keys(n).filter(k => !known.has(k)).map(k => ({ key: k, label: humanize(k), plural: humanize(k) }))]
  return order.filter(a => n[a.key]).map(a => ({ key: a.key, n: n[a.key], label: n[a.key] === 1 ? a.label : a.plural,
    to: a.key === 'pending_claim' ? { name: 'claims', query: { project: pid, status: 'pending' } } : { name: 'issues', query: { project: pid, type: a.key } } }))
}
function members(i: number) { return Object.entries(details.value[i]?.data?.counts ?? {}) }
const plural = (k: string) => (k.endsWith('y') ? `${k.slice(0, -1)}ies` : `${k}s`)
// each member count opens the page that lists that kind in the project's scope; entities are on the Members tab
const KIND_PAGE: Record<string, string> = { document: 'documents', fact: 'facts', trace: 'calcs', issue: 'issues', narrative: 'narratives', conversation: 'chat' }
const memberTo = (kind: string, pid: string) => (KIND_PAGE[kind]
  ? { name: KIND_PAGE[kind], query: { project: pid } }
  : { name: 'overview', query: { project: pid, tab: 'members' } })
function open(id: string) { router.push({ name: 'overview', query: { project: id } }) }
const creating = ref(false)
useUrlAction('new', () => { if (session.can('project') && company.value) creating.value = true })
function created(p: ProjectDetail) { creating.value = false; open(p.id) }

const activity = useQuery({
  queryKey: ['audit', { project: '', recent: true }], enabled: company,
  queryFn: () => get<{ id: number; at: string; actor: string; action: string; object_kind: string; object_id: string; project_id: string | null; details: Record<string, unknown> }[]>('/audit'),
})
const ACTION: Record<string, string> = {
  'fact.override': 'overrode a value', 'fact.override_removed': 'removed an override',
  'issue.resolve': 'resolved an issue', 'narrative.approve': 'approved a narrative',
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

    <GettingStarted />
    <section class="block">
      <div class="row head">
        <h2>{{ t.nav.projects }}</h2><span class="count">{{ list.length }}</span>
        <span class="spacer" />
        <button class="btn primary" :disabled="!session.can('project')" :title="session.can('project') ? undefined : session.whyNot('project')"
          data-testid="new-project" @click="creating = true">New project</button>
      </div>
      <div class="toolbar">
        <select v-model="kind" class="select" aria-label="Kind"><option value="">All kinds</option><option v-for="k in kinds" :key="k" :value="k">{{ k.replace(/_/g, ' ') }}</option></select>
        <select v-model="status" class="select" aria-label="Status"><option value="active">Active</option><option value="archived">Archived</option><option value="">All</option></select>
      </div>
      <QueryState :loading="projects.isLoading.value" :error="projects.error.value" :empty="!list.length"
        :empty-text="projects.data.value?.length ? 'No projects match these filters.' : 'No projects defined yet.'" @retry="projects.refetch()"
        :empty-hint="projects.data.value?.length ? 'Choose “All” in the status filter to include archived projects.'
          : 'A project groups the documents, figures and narratives of one report, customer story or tender, and keeps its figures apart from company-level ones.'">
        <template v-if="!projects.data.value?.length && session.can('project')" #empty-action>
          <button class="btn primary" @click="creating = true">Create the first project</button>
        </template>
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
            <template v-for="att in [attention(i, p.id)]" :key="'att' + p.id">
              <span v-if="!att" class="caption">…</span>
              <div v-else-if="!att.length" class="good" data-testid="card-good">
                <StatusBadge status="ok" label="good" /><span class="caption">no open data issues or pending claims</span>
              </div>
              <dl v-else class="figs" data-testid="card-attention">
                <div v-for="a in att.slice(0, MAX_SHOWN)" :key="a.key" :data-kind="a.key">
                  <dt class="caption">{{ a.label }}</dt><dd><RouterLink :to="a.to" @click.stop>{{ a.n }}</RouterLink></dd></div>
                <div v-if="att.length > MAX_SHOWN" class="more"><RouterLink class="caption" :to="{ name: 'issues', query: { project: p.id } }" @click.stop>
                  +{{ att.length - MAX_SHOWN }} more</RouterLink></div>
              </dl>
            </template>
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
.figs { display: flex; flex-wrap: wrap; gap: var(--space-2) var(--space-6); margin: 0; }
.figs dd { margin: 0; font-size: var(--font-size-lg); font-weight: var(--font-weight-semibold); }
.figs .more { align-self: flex-end; }
.good { display: flex; align-items: center; gap: var(--space-2); }
.members { display: flex; flex-wrap: wrap; gap: 0 var(--space-3); }
.members a { color: var(--text-secondary); }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-4); align-items: start; }
@media (max-width: 1100px) { .two { grid-template-columns: 1fr; } }
.activity { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.activity li { border-bottom: 1px solid var(--border-subtle); padding-bottom: var(--space-2); }
</style>
