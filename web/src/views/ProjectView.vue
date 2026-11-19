<script setup lang="ts">
// Project page (plan 3.8): summary with project-scope figures (stale traces, what changed, "recompute now"), members
// (the project's entities: add, remove as exclusion, confirm or reject suggestions), rules, activity. The board's Assumptions tab is left out
// on purpose: project assumptions are set by resolving a data issue in the project, and the summary counts them.
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { FilePenLine, Briefcase, Layers, Calculator, Trash2, ShieldCheck, Plus, XCircle, Link2 } from 'lucide-vue-next'
import { api, get, post } from '@/api/client'
import type { Document, Entity, Member, NarrativeRow, ProjectDetail, StaleSummary, TraceRow } from '@/api/types'
import { useCrumbs } from '@/composables/useCrumbs'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { basename, formatDate, humanize } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import ValueCell from '@/components/ValueCell.vue'
import AuditButton from '@/components/AuditButton.vue'
import QueryState from '@/components/QueryState.vue'
import DataHealth from '@/components/DataHealth.vue'
import Banner from '@/components/Banner.vue'
import ChangedInputs from '@/components/ChangedInputs.vue'
import EntityChip from '@/components/EntityChip.vue'
import { t } from '@/strings'

const route = useRoute()
const router = useRouter()
const qc = useQueryClient()
const session = useSession()
const ui = useUi()
// the project comes from the overview (a project selected) or, for old links, the route
const props = defineProps<{ projectId?: string }>()
const id = computed(() => props.projectId ?? String(route.params.id))
// tabs (S7); the board's Assumptions tab is left out: project assumptions are set from a data issue in the project
const TABS = ['summary', 'members', 'rules', 'activity']
const tab = computed(() => (typeof route.query.tab === 'string' && TABS.includes(route.query.tab) ? route.query.tab : 'summary'))
function setTab(name: string) { router.replace({ query: { ...route.query, tab: name } }) }

const q = useQuery({ queryKey: computed(() => ['project', id.value]), queryFn: () => get<ProjectDetail>(`/projects/${id.value}`) })
const p = computed(() => q.data.value)
// the Overview crumb leads to this project's overview (its Summary), the project stays selected
useCrumbs(() => [{ label: t.nav.overview, to: { name: 'overview', query: { project: id.value } } }, { label: p.value?.name ?? id.value }])
const def = computed(() => (p.value?.definition ?? {}) as { description?: string; rules?: { paths?: string[]; entities?: { id: string; link?: string }[]; doc_types?: string[] }; assumption_sources?: string[]; aliases?: string[] })

// -- summary ------------------------------------------------------------------------------------------------------
const traces = useQuery({ queryKey: computed(() => ['calcs', { project: id.value }]), queryFn: () => get<TraceRow[]>('/calcs', { project: id.value }) })
// stale traces still to recompute; one a recompute replaced stays stored (superseded_by) but is not counted
const staleTraces = computed(() => (traces.data.value ?? []).filter(r => r.status === 'stale' && !r.superseded_by))
// why they are stale: the inputs that changed since they ran, summed up over the project's stale traces
const staleSummary = useQuery({
  queryKey: computed(() => ['calcs', 'stale-summary', id.value, staleTraces.value.length]),
  enabled: computed(() => staleTraces.value.length > 0),
  queryFn: () => get<StaleSummary>('/calcs/stale-summary', { project: id.value }),
})
const staleChanges = computed(() => staleSummary.data.value?.changes ?? [])
const showStale = ref(false)

// -- members (S7c): the project's entities. Its documents, calculations, facts, data issues, narratives and chats are
// listed on their own pages while the project is selected, so this tab keeps only what has no page of its own.
const members = useQuery({ queryKey: computed(() => ['members', id.value, 'all']), queryFn: () => get<Member[]>(`/projects/${id.value}/members`), enabled: computed(() => tab.value === 'members' || tab.value === 'rules') })
const docs = useQuery({ queryKey: ['documents', {}], queryFn: () => get<Document[]>('/documents'), enabled: computed(() => tab.value === 'rules') })
const entities = useQuery({ queryKey: ['entities'], queryFn: () => get<Entity[]>('/entities'), staleTime: 300_000, enabled: computed(() => tab.value === 'members' || tab.value === 'rules') })
const entityById = computed(() => new Map((entities.data.value ?? []).map(e => [e.id, e])))
const entityName = (eid: string) => entityById.value.get(eid)?.name ?? eid
const entityMembers = computed(() => (members.data.value ?? []).filter(m => m.object_kind === 'entity'))
const live = (m: Member) => !['excluded', 'suggested'].includes(m.origin)
// the entities the project also reaches (its documents' main entities, what they link to, types that apply to every
// project): not members, but chat and narratives use them in the project as well
const scopeEntities = useQuery({
  queryKey: computed(() => ['project-entities', id.value]), staleTime: 60_000, enabled: computed(() => tab.value === 'members'),
  queryFn: () => get<string[]>(`/projects/${encodeURIComponent(id.value)}/entities`),
})
const byType = (ids: string[]) => {
  const by = new Map<string, string[]>()
  for (const e of ids) { const type = entityById.value.get(e)?.type ?? 'other'; by.set(type, [...(by.get(type) ?? []), e]) }
  return [...by.entries()].sort(([a], [b]) => a.localeCompare(b))
}
const linkedByType = computed(() => {
  const own = new Set(entityMembers.value.filter(live).map(m => m.object_id))
  return byType((scopeEntities.data.value ?? []).filter(e => !own.has(e)))
})
// entities that can be added: not a member yet (an excluded one can come back), and a subject (no claims or people)
const addable = computed(() => {
  const have = new Set(entityMembers.value.filter(m => m.origin !== 'excluded').map(m => m.object_id))
  return byType((entities.data.value ?? []).filter(e => !have.has(e.id) && !['claim', 'person'].includes(e.type)).map(e => e.id))
})
const addEntity = ref('')
function invalidateMembers() {
  for (const k of ['members', 'project', 'project-entities', 'documents', 'document', 'audit']) qc.invalidateQueries({ queryKey: [k] })
}
async function addMember(reason: string) {
  await post(`/projects/${id.value}/members`, { kind: 'entity', object_id: addEntity.value, reason })
  addEntity.value = ''
  invalidateMembers()
  ui.toast('success', 'Entity added')
}
async function removeMember(m: Member, reason: string) {
  await api('DELETE', `/projects/${id.value}/members/${m.object_kind}/${encodeURIComponent(m.object_id)}`, { body: { reason } })
  invalidateMembers()
  ui.toast('success', 'Entity removed; it stays excluded')
}
async function decide(m: Member, verb: 'confirm' | 'reject', reason: string) {
  await post(`/projects/${id.value}/members/${m.object_kind}/${encodeURIComponent(m.object_id)}/${verb}`, { reason })
  invalidateMembers()
}

// after a recompute: project, facts, traces, evidence, activity and overview counts
function refreshAfterChange() {
  for (const k of ['project', 'fact', 'calcs', 'calc', 'evidence', 'audit', 'overview']) qc.invalidateQueries({ queryKey: [k] })
}
const recomputing = ref(false)
async function recompute() {
  recomputing.value = true
  try {
    const r = await post<{ recomputed: unknown[]; failed: { old: string; error: string }[] }>('/calcs/recompute', { project: id.value })
    // the trace list first (the banner and counts read it), before the wider refresh queues its requests
    await Promise.all([qc.invalidateQueries({ queryKey: ['calcs'] }), qc.invalidateQueries({ queryKey: ['overview'] })])
    refreshAfterChange()
    ui.toast(r.failed.length ? 'error' : 'success', `Recomputed ${r.recomputed.length} project calculation(s)`, r.failed.map(f => f.error).join('\n') || undefined)
  } catch (e) { ui.fail(e) } finally { recomputing.value = false }
}

// -- activity -----------------------------------------------------------------------------------------------------
interface AuditRow { id: number; at: string; actor: string; action: string; object_kind: string; object_id: string; details: Record<string, unknown> }
/** what an entry acted on: a recompute lists every trace id, so it is summed up ("37 calculations, 12 new traces") */
function activityObject(e: AuditRow): string {
  if (e.action === 'calc.recompute') {
    const done = (e.details.recomputed as { old: string; new: string }[] | undefined) ?? []
    const ids = done.length ? done.map(d => d.old) : e.object_id.split(',').filter(x => x && x !== '-')
    const fresh = new Set(done.map(d => d.new)).size
    const failed = ((e.details.failed as unknown[] | undefined) ?? []).length
    return `${ids.length} calculation${ids.length === 1 ? '' : 's'}${done.length ? `, ${fresh} current trace${fresh === 1 ? '' : 's'} now` : ''}${failed ? `, ${failed} failed` : ''}`
  }
  return e.object_id
}
const activity = useQuery({
  queryKey: computed(() => ['audit', { project: id.value }]), enabled: computed(() => tab.value === 'activity' || tab.value === 'summary'),
  queryFn: () => get<AuditRow[]>('/audit', { project: id.value }),
})
const ACTION_TEXT: Record<string, string> = {
  'project.create': 'created the project', 'project.member_added': 'added member', 'project.member_removed': 'removed member', 'project.member_confirmed': 'confirmed member',
  'project.member_rejected': 'rejected suggested member', 'project_assumption.set': 'set project assumption',
  'project_assumption.removed': 'removed project assumption', 'narrative.create': 'created narrative', 'narrative.approve': 'approved narrative',
  'calc.recompute': 'recomputed calculations', 'calc.run': 'ran a calculation',
}
function activityIcon(a: string) {
  if (a.startsWith('project_assumption')) return Briefcase
  if (a.includes('removed') || a.includes('rejected')) return XCircle
  if (a.startsWith('narrative')) return FilePenLine
  if (a.startsWith('calc')) return Calculator
  return Link2
}
const reasonOf = (e: AuditRow) => (e.details.reason ?? e.details.resolution ?? '') as string

// -- summary (S7a): headline figures with the company-level value next to them, counts, recent activity -------------
const companyTraces = useQuery({ queryKey: ['calcs', {}], queryFn: () => get<TraceRow[]>('/calcs', {}), enabled: computed(() => tab.value === 'summary'), staleTime: 60_000 })
const figures = computed(() => (traces.data.value ?? []).filter(r => !r.superseded_by).flatMap(r => Object.entries(r.headline).slice(0, 1).map(([k, h]) => {
  const twin = (companyTraces.data.value ?? []).find(c => !c.project && !c.superseded_by && c.module === r.module && JSON.stringify(c.params) === JSON.stringify(r.params))
  return { key: `${r.trace_id}:${k}`, name: humanize(k), row: r, h, twin, twinH: twin?.headline[k] }
})).slice(0, 3))
const narrativesQ = useQuery({ queryKey: computed(() => ['narratives', id.value]), queryFn: () => get<NarrativeRow[]>('/narratives', { project: id.value }), enabled: computed(() => tab.value === 'summary') })
const inReview = computed(() => (narrativesQ.data.value ?? []).filter(n => n.status === 'in_review'))
const memberTotal = computed(() => Object.values(p.value?.counts ?? {}).reduce((a, b) => a + b, 0))
const memberBreakdown = computed(() => Object.entries(p.value?.counts ?? {}).filter(([k]) => k !== 'issue').map(([k, n]) => `${n} ${k === 'trace' ? 'calculation' : k === 'entity' ? 'entit' : k}${n === 1 ? (k === 'entity' ? 'y' : '') : (k === 'entity' ? 'ies' : 's')}`).join(' · '))
const period = computed(() => {
  const a = p.value?.period_from, b = p.value?.period_to
  return a ? `${formatDate(a)} – ${formatDate(b ?? null)}` : 'No period'
})

// -- members (S7c): origin filter over the entity members ------------------------------------------------------------
const originFilter = ref('')
const ORIGINS = ['rule', 'manual', 'suggested']
const originCount = (o: string) => entityMembers.value.filter(m => m.origin === o).length
const liveCount = computed(() => entityMembers.value.filter(live).length)
const visibleMembers = computed(() => entityMembers.value.filter(m => !originFilter.value || m.origin === originFilter.value))
/** a rule member's name in the Rules tab preview: a document's title or an entity's name */
function memberTitle(m: Member) {
  if (m.object_kind === 'document') return docs.data.value?.find(d => d.id === m.object_id)?.title ?? basename(m.object_id)
  if (m.object_kind === 'entity') return entityName(m.object_id)
  return m.object_id
}

// -- rules (S7d): read-only from the project definition ----------------------------------------------------------------
const ruleMembers = computed(() => (members.data.value ?? []).filter(m => m.origin === 'rule'))
</script>

<template>
  <div class="page">
    <QueryState :loading="q.isLoading.value" :error="q.error.value" @retry="q.refetch()">
      <template v-if="p">
        <!-- project header: name, KindTag, status, period; Ask (ghost), New narrative, Archive -->
        <div class="title-row">
          <h1>{{ p.name }}</h1>
          <span class="kind-tag">{{ p.kind?.replace(/_/g, ' ') }}</span>
          <StatusBadge :status="p.status" plain />
          <span class="count">{{ period }}</span>
          <div class="actions">
            <RouterLink class="btn ghost" :to="{ name: 'chat', query: { focus: `project:${p.id}`, project: p.id } }">Ask about this project</RouterLink>
            <RouterLink class="btn" :to="{ name: 'narratives', query: { new: '1', project: p.id } }">New narrative</RouterLink>
            <button class="btn" disabled title="Not available yet: archiving changes the project definition in the company profile">Archive</button>
          </div>
        </div>
        <div class="tabs" role="tablist">
          <button v-for="tb in TABS" :key="tb" role="tab" :aria-selected="tab === tb" @click="setTab(tb)">{{ humanize(tb) }}</button>
        </div>

        <Banner v-if="staleTraces.length && tab === 'summary'" type="stale" data-testid="project-stale"
          :action="recomputing ? 'Recomputing…' : 'Recompute now'" :action-disabled="recomputing || !session.can('calc')" @action="recompute">
          {{ staleTraces.length }} project trace{{ staleTraces.length === 1 ? ' is' : 's are' }} stale<template v-if="staleChanges.length">
            since {{ staleChanges.length === 1 ? 'an input' : 'inputs' }} changed: {{ staleChanges.slice(0, 2).map(c => c.label).join(', ') }}{{ staleChanges.length > 2 ? ` and ${staleChanges.length - 2} more` : '' }}.
            <template v-if="staleChanges.every(c => c.scope === 'project')">Company-level calculations are not affected.</template>
            <template v-else>{{ staleChanges.every(c => c.scope === 'company') ? 'These are' : 'Some are' }} company-level values<template v-if="staleSummary.data.value?.company_stale">, so {{ staleSummary.data.value.company_stale }} company-level trace{{ staleSummary.data.value.company_stale === 1 ? ' is' : 's are' }} stale too</template>.</template>
            <button type="button" class="link-btn" :aria-expanded="showStale" data-testid="toggle-stale-changes" @click="showStale = !showStale">{{ showStale ? 'Hide' : 'Show' }} what changed</button>
          </template><template v-else-if="staleSummary.data.value && staleSummary.data.value.unchanged === staleTraces.length">: their inputs match the values they used again (a change was undone). Recompute to mark them current.</template><template v-else> since an input changed.</template>
          <template v-if="staleChanges.length && staleSummary.data.value?.unchanged"> {{ staleSummary.data.value.unchanged }} of them use the same values as now again; recomputing marks them current.</template>
        </Banner>
        <section v-if="showStale && staleChanges.length && tab === 'summary'" class="card stale-card" aria-label="What changed">
          <ChangedInputs :changes="staleChanges" summary />
        </section>

        <!-- summary (S7a) -->
        <div v-if="tab === 'summary'" class="summary">
          <!-- <p v-if="def.aliases?.length" class="desc">Also known as {{ def.aliases.join(', ') }}. Project figures use the project's assumptions; company-level figures are shown next to them.</p> -->
          <div class="figures">
            <div v-for="f in figures" :key="f.key" class="card figure">
              <div class="fig-top"><span class="fig-name">{{ f.name }}</span><StatusBadge status="project" label="project scope" plain class="ps" /></div>
              <ValueCell :value="f.h.value" :unit="f.h.unit" :marker="`{{${f.row.trace_id}::${f.h.id}}}`" from="project figures" :status="f.row.status === 'stale' ? 'stale' : null" />
              <div class="fig-company">
                <StatusBadge status="company" />
                <ValueCell v-if="f.twinH && f.twin" :value="f.twinH.value" :unit="f.twinH.unit" :marker="`{{${f.twin.trace_id}::${f.twinH.id}}}`" from="company figures" />
                <span v-else class="muted">—</span>
                <RouterLink class="open-trace" :to="{ name: 'calc', params: { id: f.row.trace_id }, query: { project: id } }">Open trace</RouterLink>
              </div>
            </div>
            <div v-if="!traces.isLoading.value && !figures.length" class="card figure empty-fig">No calculations in this project's scope yet. Run one from Calculations with this project selected.</div>
          </div>
          <!-- <div class="counts"> -->
            <!-- <div class="card cnt"><div class="cnt-label">Members</div><div class="cnt-n">{{ memberTotal }}</div><div class="cnt-sub">{{ memberBreakdown }}</div></div> -->
            <!-- <RouterLink class="card cnt" :to="{ name: 'issues', query: { project: id } }"><div class="cnt-label">Open issues</div><div class="cnt-n">{{ p.counts.issue ?? 0 }}</div><div class="cnt-sub">within the project</div></RouterLink> -->
            <!-- <div class="card cnt"><div class="cnt-label">Stale traces</div><div class="cnt-n">{{ staleTraces.length }}</div><div class="cnt-sub">{{ staleTraces.length ? 'recompute to refresh' : 'all project traces current' }}</div></div> -->
            <!-- <div class="card cnt"><div class="cnt-label">Narratives in review</div><div class="cnt-n">{{ inReview.length }}</div><div class="cnt-sub">{{ inReview[0]?.request.slice(0, 60) ?? 'none' }}</div></div> -->
            <!-- <div class="card cnt"><div class="cnt-label">Project assumptions</div><div class="cnt-n">{{ p.assumptions.length }}</div><div class="cnt-sub">{{ p.assumptions.map(k => humanize(k.split('.').pop()!)).join(', ') || 'company-level values' }}</div></div> -->
          <!-- </div> -->
          <div class="summary-two">
          <!-- the project's data health, first, as on the all-projects overview -->
          <DataHealth :project-id="id" />
          <section class="card activity">
            <div class="card-title">Recent activity</div>
            <div v-for="e in (activity.data.value ?? []).slice(0, 5)" :key="e.id" class="act-row">
              <component :is="activityIcon(e.action)" class="ico act-ico" aria-hidden="true" />
              <div class="act-text"><div><span class="label">{{ e.actor }}</span> {{ ACTION_TEXT[e.action] ?? e.action }}: {{ activityObject(e) }}</div>
                <div v-if="reasonOf(e)" class="caption">reason: “{{ reasonOf(e) }}”</div></div>
              <span class="caption">{{ formatDate(e.at) }}</span>
            </div>
            <div v-if="!activity.isLoading.value && !activity.data.value?.length" class="muted">No recorded changes for this project.</div>
          </section>
          </div>
        </div>

        <!-- members (S7c): the project's entities; its other objects are on their own pages with the project selected -->
        <div v-else-if="tab === 'members'" class="stack">
          <div class="toolbar members-bar">
            <!-- <div class="segmented" role="group" aria-label="Origin">
              <button :aria-pressed="!originFilter" @click="originFilter = ''">All {{ members.data.value ? liveCount : '' }}</button>
              <button v-for="o in ORIGINS" :key="o" :aria-pressed="originFilter === o" @click="originFilter = o">
                {{ originCount(o) ? `${o} ${originCount(o)}` : o }}</button>
            </div> -->
            <span class="spacer" />
            <AuditButton label="Add entity" variant="primary" testid="add-member" :disabled="!session.can('project')" :disabled-reason="t.common.notAllowed"
              title="Add an entity" :description="addEntity ? `Adds ${entityName(addEntity)} to ${p.name} as a manual member.` : 'Choose an entity to add as a manual member.'" :action="addMember">
              <label class="field"><span>Entity</span>
                <select v-model="addEntity" class="select" aria-label="Entity" data-testid="add-member-entity"><option value="" disabled>Choose an entity…</option>
                  <optgroup v-for="[type, ids] in addable" :key="type" :label="humanize(type)">
                    <option v-for="e in ids" :key="e" :value="e">{{ entityName(e) !== e ? `${entityName(e)} (${e})` : e }}</option></optgroup></select></label>
            </AuditButton>
          </div>
          <QueryState :loading="members.isLoading.value" :error="members.error.value" :empty="!visibleMembers.length"
            :empty-text="originFilter ? `No ${originFilter} entities.` : 'No entity is a member of this project yet. Add one, or rely on the linked entities below.'">
            <table class="data members" data-testid="members-entity">
              <thead><tr><th colspan="5" class="group">Entities · {{ liveCount }}<template v-if="originCount('suggested')"> (+{{ originCount('suggested') }} suggested)</template></th></tr></thead>
              <tbody>
                <tr v-for="m in visibleMembers" :key="m.object_id" :class="{ excluded: m.origin === 'excluded' }">
                  <td class="obj"><span class="obj-cell"><Layers class="ico" aria-hidden="true" />
                    <span :title="m.object_id">{{ entityName(m.object_id) }}</span>
                    <span v-if="entityName(m.object_id) !== m.object_id" class="mono secondary">{{ m.object_id }}</span></span></td>
                  <td class="type secondary">{{ humanize(entityById.get(m.object_id)?.type ?? '') }}</td>
                  <td class="chip-cell"><span class="chip member" :class="{ suggested: m.origin === 'suggested' }" :title="`origin: ${m.origin}`" data-testid="member-chip">
                    <span class="chip-text">{{ m.origin }}</span></span></td>
                  <td class="reason" :title="m.reason ?? ''">{{ m.reason }}{{ m.added_by ? ` · ${m.added_by}` : '' }}</td>
                  <td class="acts">
                    <template v-if="m.origin === 'suggested'">
                      <AuditButton label="Confirm" reason-optional :disabled="!session.can('project')" :disabled-reason="t.common.notAllowed" :action="r => decide(m, 'confirm', r)" />
                      <AuditButton label="Reject" variant="ghost" :disabled="!session.can('project')" :disabled-reason="t.common.notAllowed" :action="r => decide(m, 'reject', r)" />
                    </template>
                    <AuditButton v-else-if="m.origin !== 'excluded'" label="Remove" icon-only :disabled="!session.can('project')" :disabled-reason="t.common.notAllowed"
                      title="Remove from project" description="Stored as an exclusion, so the rules do not add it again." :action="r => removeMember(m, r)">
                      <template #icon><Trash2 /></template></AuditButton>
                  </td>
                </tr>
              </tbody>
            </table>
          </QueryState>
          <section v-if="linkedByType.length" class="card rules linked" data-testid="linked-entities">
            <div class="card-head"><span class="card-title">Linked entities</span>
              <span class="caption">not members: the project reaches them through its documents and their relations, or their type applies to every project; chat and narratives use them too</span></div>
            <div v-for="[type, ids] in linkedByType" :key="type" class="rule"><span class="rule-kind">{{ humanize(type) }}</span>
              <span class="rule-vals"><EntityChip v-for="e in ids" :key="e" :id="e" /></span></div>
          </section>
          <div class="hint"><ShieldCheck aria-hidden="true" />Removing stores an exclusion with a reason, so a removed entity stays removed after a re-ingest.
            The project's documents, calculations, facts, data issues, narratives and chats are on their own pages while it is selected.</div>
        </div>


        <!-- rules (S7d): read-only; rule editing with a preview needs a profile write path (README, Known gaps) -->
        <div v-else-if="tab === 'rules'" class="rules-body">
          <section class="card rules">
            <div class="card-head"><span class="card-title">Membership rules</span><span class="caption">members are matched on every ingest and recompute</span></div>
            <div class="rule"><span class="rule-kind">Paths</span><span class="rule-vals"><code v-for="g in def.rules?.paths ?? []" :key="g" class="pill">{{ g }}</code><span v-if="!def.rules?.paths?.length" class="muted">—</span></span></div>
            <div class="rule"><span class="rule-kind">Entities</span><span class="rule-vals"><EntityChip v-for="e in def.rules?.entities ?? []" :key="e.id" :id="e.id" /><span v-if="!def.rules?.entities?.length" class="muted">—</span></span></div>
            <div class="rule"><span class="rule-kind">Document types</span><span class="rule-vals"><span v-for="d in def.rules?.doc_types ?? []" :key="d" class="pill">{{ humanize(d) }}</span><span v-if="!def.rules?.doc_types?.length" class="muted">—</span></span></div>
            <div class="rule"><span class="rule-kind">Assumption sources</span><span class="rule-vals"><code v-for="s in def.assumption_sources ?? []" :key="s" class="pill">{{ s }}</code><span v-if="!def.assumption_sources?.length" class="muted">—</span></span></div>
            <div class="card-foot" title="Not available yet: rules are part of the company profile and the API has no write path for them">
              <button class="add-link" disabled><Plus class="ico" aria-hidden="true" />Add rule</button>
              <span class="spacer" />
              <button class="btn" disabled>Discard</button><button class="btn primary" disabled>Save rules</button>
            </div>
          </section>
          <section class="card preview">
            <div class="card-head"><span class="card-title">Preview</span><span class="caption">matched now</span></div>
            <div class="stat"><Plus class="ico" aria-hidden="true" />{{ ruleMembers.length }} member{{ ruleMembers.length === 1 ? '' : 's' }} matched by the rules</div>
            <div v-for="m in ruleMembers.slice(0, 5)" :key="m.object_id" class="change"><Plus class="ico" aria-hidden="true" />
              <div><div>{{ memberTitle(m) }}</div><div class="caption">{{ m.reason }}</div></div></div>
            <div v-if="!members.isLoading.value && !ruleMembers.length" class="muted pad">No members matched by rules.</div>
          </section>
          <div class="hint full"><ShieldCheck aria-hidden="true" />Saving asks for a reason and writes the rule change and the member changes to the audit log. Manual removals (exclusions) are kept.</div>
        </div>

        <!-- activity -->
        <div v-else-if="tab === 'activity'">
          <QueryState :loading="activity.isLoading.value" :error="activity.error.value" :empty="!activity.data.value?.length" empty-text="No recorded changes for this project.">
            <section class="card activity">
              <div v-for="e in activity.data.value" :key="e.id" class="act-row">
                <component :is="activityIcon(e.action)" class="ico act-ico" aria-hidden="true" />
                <div class="act-text"><div><span class="label">{{ e.actor }}</span> {{ ACTION_TEXT[e.action] ?? e.action }}: <span class="mono" :title="e.object_id">{{ activityObject(e) }}</span></div>
                  <div v-if="reasonOf(e)" class="caption">reason: “{{ reasonOf(e) }}”</div></div>
                <span class="caption">{{ formatDate(e.at, true) }}</span>
              </div>
            </section>
          </QueryState>
        </div>
      </template>
    </QueryState>
  </div>
</template>

<style scoped>
.ico { width: 16px; height: 16px; flex: none; }
.card { background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
a.card { color: inherit; text-decoration: none; }
a.card:hover { border-color: var(--border-default); }
.summary { display: flex; flex-direction: column; gap: var(--space-3); }
.desc { margin: 0; }
/* headline figures: 3 cards (373 × 104), padding 14 16 */
.figures { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-4); }
.figure { padding: 14px var(--space-4); display: flex; flex-direction: column; gap: var(--space-2); align-items: flex-start; }
.empty-fig { grid-column: 1 / -1; color: var(--text-tertiary); }
.fig-top { display: flex; align-items: center; gap: var(--space-2); }
.fig-name { font-weight: var(--font-weight-semibold); }
.ps { color: var(--status-info-fg); font-size: var(--font-size-xs); }
.fig-company { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.open-trace { font-size: var(--font-size-xs); }
/* counts: 5 cards */
.counts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-4); }
.cnt { padding: var(--space-3) 14px; display: flex; flex-direction: column; gap: 2px; }
.cnt-label { font-size: var(--font-size-xs); color: var(--text-tertiary); }
.cnt-n { font-size: var(--font-size-xl); font-weight: var(--font-weight-semibold); line-height: 28px; }
.cnt-sub { font-size: var(--font-size-xs); color: var(--text-secondary); }
/* recent activity */
.activity { padding: 14px var(--space-4); display: flex; flex-direction: column; }
.summary-two { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: var(--space-4); align-items: start; }
@media (max-width: 1100px) { .summary-two { grid-template-columns: minmax(0, 1fr); } }
.act-row { display: flex; align-items: flex-start; gap: 10px; padding: var(--space-2) 0; }
.act-ico { margin-top: 2px; color: var(--icon-default); }
.act-text { flex: 1; min-width: 0; overflow-wrap: anywhere; }
/* members */
.members-bar { margin-bottom: 0; }
.segmented { display: inline-flex; border: 1px solid var(--border-default); border-radius: var(--radius-sm); overflow: hidden; }
.segmented button { font: inherit; height: 32px; padding: 0 var(--space-3); background: var(--bg-surface); color: var(--text-primary); border: 0; border-right: 1px solid var(--border-default); cursor: pointer; }
.segmented button:last-child { border-right: 0; }
.segmented button[aria-pressed='true'] { background: var(--bg-selected); color: var(--text-link); font-weight: var(--font-weight-semibold); }
table.members { table-layout: fixed; margin-bottom: var(--space-2); }
.members th.group { background: var(--bg-muted); color: var(--text-primary); padding-left: var(--space-4); }
.members td { height: 40px; }
.obj { width: 380px; }
.members td.type { width: 140px; }
.obj-cell .secondary { flex: none; font-size: var(--font-size-xs); }
.linked .caption { flex: 1; min-width: 0; }
.obj-cell { display: flex; align-items: center; gap: 10px; min-width: 0; padding-left: var(--space-2); }
.obj-cell a, .obj-cell span, .obj-cell .obj-link { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.obj-link { font: inherit; color: var(--text-link); background: none; border: 0; padding: 0; cursor: pointer; text-align: left; min-width: 0; }
.obj-link:hover { text-decoration: underline; }
.obj-link:focus-visible { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: 2px; }
.obj-cell .ico { color: var(--icon-default); }
.group-sub { font-weight: var(--font-weight-regular); color: var(--text-secondary); }
.chip-cell { width: 220px; }
.chip.member { background: var(--bg-surface); border-color: var(--border-default); }
.chip.member.suggested { border: 1px dotted var(--border-strong); }
.chip.member .chip-text { flex: none; }
.chip.member .scope { flex: 0 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.reason { font-size: var(--font-size-xs); color: var(--text-secondary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.acts { text-align: right; white-space: nowrap; width: 190px; }
.acts > * + * { margin-left: var(--space-2); }
tr.excluded td { opacity: 0.6; }
.grow { flex: 1; min-width: 0; }
.src { display: inline-flex; align-items: center; gap: 6px; }
.src .ico { width: 14px; height: 14px; color: var(--icon-default); }
.empty { padding: var(--space-6); color: var(--text-tertiary); }
/* rules: rules card 716 + preview 420 */
.rules-body { display: grid; grid-template-columns: minmax(0, 716px) minmax(0, 420px); gap: var(--space-4); align-items: start; }
.hint.full { grid-column: 1 / -1; }
.card-head { display: flex; align-items: baseline; gap: var(--space-2); padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--border-subtle); }
.rule { display: flex; align-items: center; gap: var(--space-3); min-height: 52px; padding: var(--space-2) var(--space-4); border-bottom: 1px solid var(--border-subtle); }
.rule-kind { width: 150px; flex: none; font-weight: var(--font-weight-semibold); }
.rule-vals { display: flex; gap: 6px; flex-wrap: wrap; }
.card-foot { display: flex; align-items: center; gap: var(--space-2); padding: var(--space-3) var(--space-4); }
.add-link { display: inline-flex; align-items: center; gap: 4px; font: inherit; color: var(--text-link); background: none; border: 0; padding: 0; cursor: pointer; }
.add-link:disabled { color: var(--text-disabled); cursor: not-allowed; }
.pill { display: inline-block; padding: 1px 6px; border: 1px solid var(--border-default); border-radius: var(--radius-sm); font-size: var(--font-size-xs); }
.preview .stat { display: flex; align-items: center; gap: 6px; padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--border-subtle); font-weight: var(--font-weight-semibold); }
.change { display: flex; gap: var(--space-2); align-items: flex-start; padding: var(--space-2) var(--space-4); }
.change .ico, .stat .ico { color: var(--status-success-fg); width: 14px; height: 14px; margin-top: 3px; }
.pad { padding: var(--space-3) var(--space-4); }
.stale-card { padding: var(--space-3) var(--space-4); margin-bottom: var(--space-3); }
.link-btn { font: inherit; color: var(--text-link); background: none; border: 0; padding: 0; margin-left: 0.3em; cursor: pointer; text-decoration: underline; }
</style>
