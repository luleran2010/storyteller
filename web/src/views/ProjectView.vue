<script setup lang="ts">
// Project page (plan 3.8): summary with project-scope figures, members (add, remove as exclusion, confirm or reject
// suggestions), project assumptions (with the company-level value they replace; add, edit, remove; stale traces and
// "recompute now"), rules, activity.
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQueries, useQuery, useQueryClient } from '@tanstack/vue-query'
import { MessageCircle, FilePenLine, RefreshCw, Briefcase, Building2 } from 'lucide-vue-next'
import { api, get, post } from '@/api/client'
import type { Document, EvidenceFact, Member, ProjectDetail, TraceRow } from '@/api/types'
import { useCrumbs } from '@/composables/useCrumbs'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { basename, formatDate, humanize } from '@/lib/format'
import { docPath } from '@/router'
import StatusBadge from '@/components/StatusBadge.vue'
import ValueCell from '@/components/ValueCell.vue'
import AuditButton from '@/components/AuditButton.vue'
import QueryState from '@/components/QueryState.vue'
import { t } from '@/strings'

const route = useRoute()
const router = useRouter()
const qc = useQueryClient()
const session = useSession()
const ui = useUi()
const id = computed(() => String(route.params.id))
const tab = computed(() => (typeof route.query.tab === 'string' ? route.query.tab : 'summary'))
function setTab(name: string) { router.replace({ query: { ...route.query, tab: name } }) }

const q = useQuery({ queryKey: computed(() => ['project', id.value]), queryFn: () => get<ProjectDetail>(`/projects/${id.value}`) })
const p = computed(() => q.data.value)
useCrumbs(() => [{ label: t.nav.projects, to: { name: 'projects' } }, { label: p.value?.name ?? id.value }])
const def = computed(() => (p.value?.definition ?? {}) as { rules?: { paths?: string[]; entities?: { id: string; link?: string }[]; doc_types?: string[] }; assumption_sources?: string[]; aliases?: string[] })

// -- summary ------------------------------------------------------------------------------------------------------
const traces = useQuery({ queryKey: computed(() => ['calcs', { project: id.value }]), queryFn: () => get<TraceRow[]>('/calcs', { project: id.value }) })
const staleTraces = computed(() => (traces.data.value ?? []).filter(r => r.status === 'stale'))

// -- members ------------------------------------------------------------------------------------------------------
const members = useQuery({ queryKey: computed(() => ['members', id.value, 'all']), queryFn: () => get<Member[]>(`/projects/${id.value}/members`), enabled: computed(() => tab.value === 'members') })
const memberGroups = computed(() => {
  const by = new Map<string, Member[]>()
  for (const m of members.data.value ?? []) by.set(m.object_kind, [...(by.get(m.object_kind) ?? []), m])
  return [...by.entries()].sort()
})
const docs = useQuery({ queryKey: ['documents', {}], queryFn: () => get<Document[]>('/documents'), enabled: computed(() => tab.value === 'members') })
const addDoc = ref('')
function invalidateMembers() {
  for (const k of ['members', 'project', 'documents', 'document', 'audit']) qc.invalidateQueries({ queryKey: [k] })
}
async function addMember(reason: string) {
  await post(`/projects/${id.value}/members`, { kind: 'document', object_id: addDoc.value, reason })
  addDoc.value = ''
  invalidateMembers()
  ui.toast('success', 'Member added')
}
async function removeMember(m: Member, reason: string) {
  await api('DELETE', `/projects/${id.value}/members/${m.object_kind}/${m.object_id}`, { body: { reason } })
  invalidateMembers()
  ui.toast('success', 'Member removed; it stays excluded')
}
async function decide(m: Member, verb: 'confirm' | 'reject', reason: string) {
  await post(`/projects/${id.value}/members/${m.object_kind}/${encodeURIComponent(m.object_id)}/${verb}`, { reason })
  invalidateMembers()
}
function memberLink(m: Member) {
  switch (m.object_kind) {
    case 'document': return { path: docPath(m.object_id) }
    case 'trace': return { name: 'calc', params: { id: m.object_id } }
    case 'narrative': return { name: 'narrative', params: { id: m.object_id } }
    case 'conversation': return { name: 'chat', params: { id: m.object_id } }
    case 'issue': return { name: 'issues', query: { issue: m.object_id } }
    default: return null
  }
}
const ORIGIN_TONE: Record<string, string> = { rule: 'current', derived: 'reported', manual: 'in_review', suggested: 'pending', excluded: 'rejected' }

// -- assumptions --------------------------------------------------------------------------------------------------
const keys = computed(() => p.value?.assumptions ?? [])
const facts = useQueries({ queries: computed(() => keys.value.map(k => ({
  queryKey: ['fact', k, id.value], queryFn: () => get<EvidenceFact>(`/facts/${k}`, { project: id.value }), retry: false,
}))) })
const companyFacts = useQueries({ queries: computed(() => keys.value.map(k => ({
  queryKey: ['fact', k, null], queryFn: () => get<EvidenceFact>(`/facts/${k}`), retry: false,
}))) })
const newKey = ref('')
const newValue = ref('')
const newUnit = ref('')
function refreshAssumptions() {
  for (const k of ['project', 'fact', 'calcs', 'calc', 'evidence', 'audit', 'overview']) qc.invalidateQueries({ queryKey: [k] })
}
async function setAssumption(key: string, value: string, unit: string | null, reason: string) {
  const r = await post<{ stale: string[] }>(`/facts/${key}/override`, { value, unit: unit || null, reason, project: id.value })
  refreshAssumptions()
  ui.toast('success', `Assumption saved; ${r.stale.length} project calculation(s) are now stale`)
}
async function removeAssumption(key: string, reason: string) {
  await api('DELETE', `/facts/${key}/override`, { body: { reason, project: id.value } })
  refreshAssumptions()
  ui.toast('success', 'Assumption removed')
}
function source(f?: EvidenceFact) {
  const e = f?.evidence?.[0]
  if (!e) return { manual: false, text: '—' }
  return e.source ? { manual: false, text: basename(e.source), source: e.source, locator: e.locator } : { manual: true, text: `Manual: “${e.quote ?? ''}”` }
}
const recomputing = ref(false)
async function recompute() {
  recomputing.value = true
  try {
    const r = await post<{ recomputed: unknown[]; failed: { old: string; error: string }[] }>('/calcs/recompute', { project: id.value })
    refreshAssumptions()
    ui.toast(r.failed.length ? 'error' : 'success', `Recomputed ${r.recomputed.length} project calculation(s)`, r.failed.map(f => f.error).join('\n') || undefined)
  } catch (e) { ui.fail(e) } finally { recomputing.value = false }
}

// -- activity -----------------------------------------------------------------------------------------------------
const activity = useQuery({
  queryKey: computed(() => ['audit', { project: id.value }]), enabled: computed(() => tab.value === 'activity'),
  queryFn: () => get<{ id: number; at: string; actor: string; action: string; object_kind: string; object_id: string; details: Record<string, unknown> }[]>('/audit', { project: id.value }),
})
</script>

<template>
  <div class="page">
    <QueryState :loading="q.isLoading.value" :error="q.error.value" @retry="q.refetch()">
      <template v-if="p">
        <div class="page-header">
          <div>
            <div class="row"><h1>{{ p.name }}</h1><span class="badge tone-neutral kind">{{ p.kind?.replace(/_/g, ' ') }}</span><StatusBadge :status="p.status" /></div>
            <div class="sub caption">{{ p.period_from ? `${formatDate(p.period_from)} – ${formatDate(p.period_to)}` : 'No period' }} · <span class="mono">{{ p.id }}</span></div>
          </div>
          <div class="row">
            <RouterLink class="btn link" :to="{ name: 'chat', query: { focus: `project:${p.id}`, project: p.id } }"><MessageCircle class="ico" />Ask about this project</RouterLink>
            <RouterLink class="btn" :to="{ name: 'narratives', query: { new: '1', project: p.id } }"><FilePenLine class="ico" />New narrative</RouterLink>
            <button class="btn" disabled title="Not available yet: archiving changes the project definition in the company profile">Archive</button>
          </div>
        </div>
        <div class="tabs" role="tablist">
          <button v-for="tb in ['summary', 'members', 'assumptions', 'rules', 'activity']" :key="tb" role="tab" :aria-selected="tab === tb" @click="setTab(tb)">{{ humanize(tb) }}</button>
        </div>

        <div v-if="staleTraces.length && (tab === 'summary' || tab === 'assumptions')" class="banner tone-warning row" role="status" data-testid="project-stale">
          <span>{{ staleTraces.length }} project calculation(s) are stale since an input changed. Company-level calculations are not affected.</span>
          <span class="spacer" />
          <button class="btn sm" :disabled="recomputing || !session.can('calc')" @click="recompute"><RefreshCw class="ico" />Recompute now</button>
        </div>

        <!-- summary -->
        <div v-if="tab === 'summary'" class="stack">
          <div class="row counts">
            <div v-for="(n, k) in p.counts" :key="k" class="panel count"><div class="value-headline">{{ n }}</div><div class="caption">{{ k }}s</div></div>
            <div class="panel count"><div class="value-headline">{{ p.assumptions.length }}</div><div class="caption">assumptions</div></div>
          </div>
          <section>
            <div class="row"><h2>Figures in project scope</h2><StatusBadge status="project_assumption" label="project scope" /></div>
            <QueryState :loading="traces.isLoading.value" :error="traces.error.value" :empty="!traces.data.value?.length"
              empty-text="No calculations in this project's scope yet. Run one from Calculations with this project selected.">
              <div class="cards">
                <div v-for="r in traces.data.value" :key="r.trace_id" class="card panel">
                  <div class="row"><RouterLink :to="{ name: 'calc', params: { id: r.trace_id } }" class="label">{{ r.module }}</RouterLink><StatusBadge :status="r.status" /></div>
                  <div class="caption">{{ Object.values(r.params).map(v => Array.isArray(v) ? v.join('+') : v).join(', ') }}</div>
                  <div v-for="(h, k) in r.headline" :key="k" class="hv"><span class="caption">{{ humanize(String(k)) }}</span>
                    <ValueCell :value="h.value" :unit="h.unit" :marker="`{{${r.trace_id}::${h.id}}}`" from="project figures" :status="r.status === 'stale' ? 'stale' : null" /></div>
                  <RouterLink class="caption" :to="{ name: 'calcs', query: { module: r.module, scope: 'all' } }"><Building2 class="ico" />company-level {{ r.module }}</RouterLink>
                </div>
              </div>
            </QueryState>
          </section>
        </div>

        <!-- members -->
        <div v-else-if="tab === 'members'" class="stack">
          <div class="panel panel-pad row add">
            <span class="label">Add a document</span>
            <select v-model="addDoc" class="select grow" aria-label="Document" data-testid="add-member-doc"><option value="" disabled>Choose a document…</option>
              <option v-for="d in docs.data.value ?? []" :key="d.id" :value="d.id">{{ d.id }}</option></select>
            <AuditButton label="Add to project" variant="primary" :disabled="!addDoc || !session.can('project')" :disabled-reason="t.common.notAllowed"
              title="Add a member" :description="`Adds ${addDoc} to ${p.name} as a manual member.`" :action="addMember" />
          </div>
          <QueryState :loading="members.isLoading.value" :error="members.error.value" :empty="!members.data.value?.length">
            <section v-for="[kind, list] in memberGroups" :key="kind" class="table-wrap">
              <table class="data" :data-testid="`members-${kind}`">
                <thead><tr><th>{{ humanize(kind) }}s ({{ list.length }})</th><th>Origin</th><th>Reason</th><th>By</th><th /></tr></thead>
                <tbody>
                  <tr v-for="m in list" :key="m.object_id" :class="{ excluded: m.origin === 'excluded' }">
                    <td class="obj"><RouterLink v-if="memberLink(m)" :to="memberLink(m)!">{{ m.object_id }}</RouterLink><span v-else>{{ m.object_id }}</span></td>
                    <td><StatusBadge :status="ORIGIN_TONE[m.origin] ?? 'unknown'" :label="m.origin" /></td>
                    <td class="caption reason">{{ m.reason }}</td>
                    <td class="caption">{{ m.added_by }}</td>
                    <td class="acts">
                      <template v-if="m.origin === 'suggested'">
                        <AuditButton label="Confirm" size="sm" variant="primary" reason-optional :disabled="!session.can('project')" :disabled-reason="t.common.notAllowed" :action="r => decide(m, 'confirm', r)" />
                        <AuditButton label="Reject" size="sm" :disabled="!session.can('project')" :disabled-reason="t.common.notAllowed" :action="r => decide(m, 'reject', r)" />
                      </template>
                      <AuditButton v-else-if="m.origin !== 'excluded'" label="Remove" size="sm" variant="link" :disabled="!session.can('project')" :disabled-reason="t.common.notAllowed"
                        title="Remove from project" description="Stored as an exclusion, so rules and derived memberships do not add it again." :action="r => removeMember(m, r)" />
                    </td>
                  </tr>
                </tbody>
              </table>
            </section>
          </QueryState>
        </div>

        <!-- assumptions -->
        <div v-else-if="tab === 'assumptions'" class="stack">
          <div class="row">
            <span class="caption">Only attributes the company profile allows (project_override) can be set. Each change needs a reason, is audited, and marks dependent project calculations stale.</span>
            <span class="spacer" />
            <AuditButton label="Add assumption" variant="primary" :disabled="!session.can('assumption')" :disabled-reason="t.common.notAllowed"
              title="Add a project assumption" :action="r => setAssumption(newKey, newValue, newUnit, r)">
              <label class="field"><span>Attribute</span>
                <select v-model="newKey" class="select" data-testid="assumption-key"><option value="" disabled>Choose…</option>
                  <option v-for="k in session.profile?.assumption_keys ?? []" :key="k" :value="k">{{ k }}</option></select></label>
              <div class="row"><label class="field grow"><span>Value</span><input v-model="newValue" class="input" data-testid="assumption-value"></label>
                <label class="field"><span>Unit</span><input v-model="newUnit" class="input" placeholder="as company value"></label></div>
            </AuditButton>
          </div>
          <div v-if="!keys.length" class="panel empty">No project assumptions. Company-level values are used.</div>
          <div v-else class="table-wrap">
            <table class="data" data-testid="assumptions">
              <thead><tr><th>Attribute</th><th>Project value</th><th>Source</th><th>Replaces (company level)</th><th /></tr></thead>
              <tbody>
                <tr v-for="(k, i) in keys" :key="k">
                  <td><span class="label">{{ humanize(k.split('.').slice(-1)[0]) }}</span><div class="caption mono">{{ k }}</div></td>
                  <td><span class="row pv"><Briefcase class="ico" /><ValueCell :value="facts[i]?.data?.value" :unit="facts[i]?.data?.unit" :marker="`{{fact:${id}/${k}}}`" from="project assumptions" /></span></td>
                  <td class="caption src">{{ source(facts[i]?.data).text }}</td>
                  <td><ValueCell v-if="companyFacts[i]?.data" :value="companyFacts[i]!.data!.value" :unit="companyFacts[i]!.data!.unit" :marker="`{{fact:${k}}}`" from="company value" />
                    <span v-else class="caption">—</span></td>
                  <td class="acts">
                    <AuditButton v-if="source(facts[i]?.data).manual" label="Remove" size="sm" variant="link" :disabled="!session.can('assumption')" :disabled-reason="t.common.notAllowed"
                      title="Remove project assumption" :description="`The project uses the company-level value of ${k} again.`" :action="r => removeAssumption(k, r)" />
                    <span v-else class="caption">from a project document</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- rules -->
        <div v-else-if="tab === 'rules'" class="stack">
          <div class="panel panel-pad stack">
            <div><div class="section-label">Paths</div><code v-for="g in def.rules?.paths ?? []" :key="g" class="pill">{{ g }}</code><span v-if="!def.rules?.paths?.length" class="caption">—</span></div>
            <div><div class="section-label">Entities</div><span v-for="e in def.rules?.entities ?? []" :key="e.id" class="pill">{{ e.id }}{{ e.link === 'main' ? ' (main)' : '' }}</span><span v-if="!def.rules?.entities?.length" class="caption">—</span></div>
            <div><div class="section-label">Shared document types</div><span v-for="d in def.rules?.doc_types ?? []" :key="d" class="pill">{{ d }}</span><span v-if="!def.rules?.doc_types?.length" class="caption">—</span></div>
            <div><div class="section-label">Assumption sources</div><code v-for="s in def.assumption_sources ?? []" :key="s" class="pill">{{ s }}</code><span v-if="!def.assumption_sources?.length" class="caption">—</span></div>
          </div>
          <p class="caption">Rules are part of the company profile. Editing them with a preview of the member changes needs a profile write path in the API, which does not exist yet.</p>
        </div>

        <!-- activity -->
        <div v-else-if="tab === 'activity'">
          <QueryState :loading="activity.isLoading.value" :error="activity.error.value" :empty="!activity.data.value?.length" empty-text="No recorded changes for this project.">
            <div class="table-wrap"><table class="data">
              <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Object</th><th>Why</th></tr></thead>
              <tbody><tr v-for="e in activity.data.value" :key="e.id">
                <td class="caption">{{ formatDate(e.at, true) }}</td><td>{{ e.actor }}</td><td><code>{{ e.action }}</code></td>
                <td class="caption mono obj">{{ e.object_id }}</td><td>{{ e.details.reason ?? e.details.resolution ?? '' }}</td></tr></tbody>
            </table></div>
          </QueryState>
        </div>
      </template>
    </QueryState>
  </div>
</template>

<style scoped>
.ico { width: 14px; height: 14px; flex: none; }
.kind { text-transform: uppercase; }
.sub { margin-top: var(--space-1); }
.banner { padding: var(--space-2) var(--space-3); border: 1px solid; border-radius: var(--radius-md); margin-bottom: var(--space-4); gap: var(--space-2); }
.counts { gap: var(--space-3); }
.count { padding: var(--space-3) var(--space-4); min-width: 120px; }
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: var(--space-3); margin-top: var(--space-2); }
.card { padding: var(--space-3) var(--space-4); display: flex; flex-direction: column; gap: var(--space-1); }
.hv { display: flex; justify-content: space-between; gap: var(--space-2); }
.add { gap: var(--space-3); }
.grow { flex: 1; min-width: 0; }
.obj { max-width: 420px; word-break: break-all; }
.reason { max-width: 320px; }
.acts { text-align: right; white-space: nowrap; }
tr.excluded td { opacity: 0.6; }
.pv { gap: 4px; color: var(--status-info-fg); }
.src { max-width: 280px; }
.pill { display: inline-block; margin: 2px 4px 2px 0; padding: 1px 6px; border: 1px solid var(--border-default); border-radius: var(--radius-sm); font-size: var(--font-size-xs); }
</style>
