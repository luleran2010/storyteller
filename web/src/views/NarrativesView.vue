<script setup lang="ts">
// Narratives (plan 3.5). S5a list: title row with count and "New narrative", filters, table Title · Audience · Status ·
// Sentence flags · Project · Updated · action, and the "Outdated" note. S5b request (?new=1, also pre-filled from the
// chat hand-off ?request=...): a page with the workflow steps, the request form and "What happens next".
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Flag, Search, X, Info, Users, FileText, BarChart3, Plus, Layers } from 'lucide-vue-next'
import { api, get, post } from '@/api/client'
import type { Narrative, NarrativeRow, NarrativeTemplate } from '@/api/types'
import { useNarrativeTemplates, LENGTHS, type Length } from '@/composables/useNarrativeTemplates'
import { useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useUrlFilters } from '@/composables/useUrlFilters'
import { useSession } from '@/stores/session'
import { formatDate } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import AuditButton from '@/components/AuditButton.vue'
import { useUi } from '@/stores/ui'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import WorkflowSteps from '@/components/WorkflowSteps.vue'
import { t } from '@/strings'

const route = useRoute()
const router = useRouter()
const qc = useQueryClient()
const session = useSession()
const ui = useUi()
const { projectId, project, projects, setProject } = useScope()
const requesting = computed(() => !!route.query.new)
useCrumbs(() => requesting.value
  ? [{ label: t.nav.narratives, to: { name: 'narratives', query: projectId.value ? { project: projectId.value } : {} } }, { label: 'New narrative' }]
  : [{ label: t.nav.narratives }])

const q = useQuery({
  queryKey: computed(() => ['narratives', projectId.value ?? '']),
  queryFn: () => get<NarrativeRow[]>('/narratives', projectId.value ? { project: projectId.value } : {}),
})

const AUDIENCES: Record<string, string> = { customer: 'customer', report: 'report / auditor', management: 'management' }
function status(n: NarrativeRow) { return n.outdated ? 'outdated' : n.status === 'created' ? 'draft' : n.status }

// -- list filters (S5a) -------------------------------------------------------------------------------------------
const filters = useUrlFilters()
const search = filters.text('q')
const fStatus = filters.text('status')
const fAudience = filters.text('audience')
const fFlags = filters.text('flags')
const rows = computed(() => (q.data.value ?? []).filter(n => {
  const s = search.value.trim().toLowerCase()
  if (s && !n.request.toLowerCase().includes(s)) return false
  if (fStatus.value && status(n) !== fStatus.value) return false
  if (fAudience.value && n.audience !== fAudience.value) return false
  if (fFlags.value === 'open' && !n.flags_open) return false
  if (fFlags.value === 'overridden' && !n.flags_overridden) return false
  if (fFlags.value === 'none' && (n.flags_open || n.flags_overridden)) return false
  return true
}))
const countLine = computed(() => `${rows.value.length} narrative${rows.value.length === 1 ? '' : 's'}${projectId.value ? ` in ${project.value?.name ?? projectId.value}` : ''}`)
// removal (with a reason, audited); an approved narrative needs the approve right
function canRemove(n: NarrativeRow) { return session.can(n.status === 'approved' ? 'approve' : 'narrative') }
async function remove(n: NarrativeRow, reason: string) {
  await api('DELETE', `/narratives/${n.id}`, { body: { reason } })
  ui.toast('success', `Removed “${n.request}”`)
  qc.invalidateQueries({ queryKey: ['narratives'] })
}
function pickProject(e: Event) { const v = (e.target as HTMLSelectElement).value; setProject(v || null) }

// -- request (plan 3.5 step 1, S5b) -------------------------------------------------------------------------------
const request = ref('')
const audience = ref('customer')
const target = ref<string>('')
const templateId = ref('')
const entityIds = ref<string[]>([])
const length = ref<Length>('medium')
const busy = ref(false)
const error = ref('')
const AUDIENCE_CARDS = [
  { key: 'customer', label: 'Customer', sub: 'Their own figures: Scope 1, FuelEU balance, fuel use', icon: Users },
  { key: 'report', label: 'Report / auditor', sub: 'Method, boundary, assumptions, uncertainty', icon: FileText },
  { key: 'management', label: 'Management', sub: 'Headline, change, risk', icon: BarChart3 },
]
const { templates, templateName } = useNarrativeTemplates()
const audienceTemplates = computed(() => (templates.data.value ?? []).filter(x => x.audience === audience.value))
const template = computed<NarrativeTemplate | undefined>(() => audienceTemplates.value.find(x => x.id === templateId.value))
// the annual report and company-level templates are always company level (plan 3.5, rule 6)
const companyOnly = computed(() => audience.value === 'report' || template.value?.scope === 'company')
const needsProject = computed(() => template.value?.scope === 'project' && !target.value)
watch(companyOnly, c => { if (c) target.value = '' })
watch(audience, () => { if (templateId.value && !template.value) templateId.value = '' })
// a template presets the topic (unless the user typed their own), the entities and the length
let presetTopic = ''
watch(templateId, () => {
  const x = template.value
  if (!x) return
  if (!request.value.trim() || request.value === presetTopic) request.value = x.topic
  presetTopic = x.topic
  if (x.entities.length) entityIds.value = x.entities.map(e => e.id)     // a template without entities keeps the chosen ones
  length.value = x.length
})

// entities: chips plus a search over the entity list (the same cached list the entity chips use). Claims (governed
// by the claim register) and people (document authors) are not subjects of a narrative; the API refuses them too.
const NOT_SUBJECTS = new Set(['claim', 'person'])
const entities = useQuery({
  queryKey: ['entities'], staleTime: 300_000,
  queryFn: () => get<{ id: string; name: string; type: string; aliases: string[] }[]>('/entities'),
})
const entitySearch = ref('')
const addingEntity = ref(false)
// with a project chosen, only that project's entities are offered: its members, its documents' main entities, what they
// link to, and the types that belong to no project (the API decides; the profile names those types)
const projectEntities = useQuery({
  queryKey: computed(() => ['project-entities', target.value]), staleTime: 60_000,
  enabled: computed(() => !!target.value),
  queryFn: () => get<string[]>(`/projects/${encodeURIComponent(target.value)}/entities`),
})
const allowed = computed(() => (target.value && projectEntities.data.value ? new Set(projectEntities.data.value) : null))
const targetName = computed(() => (projects.data.value ?? []).find(p => p.id === target.value)?.name ?? target.value)
const entityMatches = computed(() => {
  const s = entitySearch.value.trim().toLowerCase()
  const offered = (entities.data.value ?? [])
    .filter(e => !NOT_SUBJECTS.has(e.type) && !entityIds.value.includes(e.id) && (!allowed.value || allowed.value.has(e.id)))
  if (!s) return allowed.value ? offered.slice(0, 25) : []      // a project's few entities are listed before typing
  return offered.filter(e => `${e.id} ${e.name} ${e.aliases.join(' ')}`.toLowerCase().includes(s)).slice(0, 8)
})
function addEntity(id: string) {
  if (!entityIds.value.includes(id)) entityIds.value = [...entityIds.value, id]
  entitySearch.value = ''; addingEntity.value = false
}
function removeEntity(id: string) { entityIds.value = entityIds.value.filter(x => x !== id) }
function entityLabel(id: string) { const e = entities.data.value?.find(x => x.id === id); return e && e.name !== e.id ? `${e.id} · ${e.name}` : id }

watch(requesting, v => {
  if (v) {
    request.value = typeof route.query.request === 'string' ? route.query.request : ''
    target.value = projectId.value ?? ''
    templateId.value = ''; entityIds.value = []; length.value = 'medium'; presetTopic = ''
    error.value = ''
  }
}, { immediate: true })
function start() { router.push({ query: { ...route.query, new: '1' } }) }
function cancel() { const q2 = { ...route.query }; delete q2.new; delete q2.request; router.replace({ query: q2 }) }
async function create() {
  busy.value = true; error.value = ''
  try {
    const n = await post<Narrative>('/narratives', {
      request: request.value, audience: audience.value, project: target.value || null, template: templateId.value || null,
      entities: entityIds.value, length: length.value, language: 'en',
    })
    qc.invalidateQueries({ queryKey: ['narratives'] })
    router.push({ name: 'narrative', params: { id: n.id }, query: { plan: '1', ...(projectId.value ? { project: projectId.value } : {}) } })
  } catch (e) { error.value = (e as Error).message } finally { busy.value = false }
}
const NEXT = [
  'Storyteller proposes a content plan: claims bound to facts and calculation steps.',
  'You review the claims and any plan flags before text is written.',
  'The writer drafts the text; every number stays linked to its evidence.',
  'The head of sustainability approves; then export as PDF.',
]
</script>

<template>
  <!-- S5b Narrative · Request -->
  <div v-if="requesting" class="page">
    <div class="title-row"><h1>New narrative</h1></div>
    <WorkflowSteps :current="1" />
    <div class="request-body">
      <form class="card request-form" aria-label="New narrative" @submit.prevent="create">
        <div class="fields">
          <div class="frow">
            <span class="flabel" id="lbl-audience">Audience</span>
            <div class="fcontrol">
              <div class="options" role="radiogroup" aria-labelledby="lbl-audience" data-testid="audience">
                <label v-for="a in AUDIENCE_CARDS" :key="a.key" class="option" :class="{ on: audience === a.key }">
                  <input v-model="audience" type="radio" name="audience" :value="a.key" :data-testid="`audience-${a.key}`">
                  <component :is="a.icon" class="ico" aria-hidden="true" />
                  <span class="opt-text"><span class="opt-label">{{ a.label }}</span><span class="opt-sub">{{ a.sub }}</span></span>
                </label>
              </div>
              <span class="helper">Sets what the text focuses on and which templates are offered.</span>
            </div>
          </div>
          <div class="frow">
            <label class="flabel" for="f-template">Template</label>
            <div class="fcontrol">
              <select id="f-template" v-model="templateId" class="select wide" data-testid="template">
                <option value="">No template</option>
                <option v-for="x in audienceTemplates" :key="x.id" :value="x.id">{{ x.name }}</option></select>
              <span v-if="template?.description" class="helper" data-testid="template-description">{{ template.description }}</span>
              <span class="helper">{{ audienceTemplates.length }} template{{ audienceTemplates.length === 1 ? '' : 's' }} for the {{ AUDIENCES[audience] }} audience (from the company profile)</span>
            </div>
          </div>
          <div class="frow">
            <label class="flabel" for="f-topic">Topic</label>
            <div class="fcontrol">
              <textarea id="f-topic" v-model="request" class="textarea wide topic" rows="2" data-testid="request"
                placeholder="e.g. W-32DF fuel consumption and emissions for the NordShip tender" />
            </div>
          </div>
          <div class="frow">
            <span class="flabel">Entities</span>
            <div class="fcontrol">
              <div class="inline" data-testid="entities">
                <span v-for="id in entityIds" :key="id" class="ent-chip"><Layers class="ico" aria-hidden="true" />{{ entityLabel(id) }}
                  <button type="button" class="ent-x" :aria-label="`Remove ${id}`" @click="removeEntity(id)"><X aria-hidden="true" /></button></span>
                <div v-if="addingEntity" class="ent-search">
                  <input v-model="entitySearch" class="input" type="search" placeholder="Product, customer, vessel…" aria-label="Search entities"
                    data-testid="entity-search" autofocus @keydown.enter.prevent="entityMatches[0] && addEntity(entityMatches[0].id)"
                    @keydown.esc="addingEntity = false; entitySearch = ''">
                  <ul v-if="entityMatches.length" class="ent-list" aria-label="Matching entities">
                    <li v-for="e in entityMatches" :key="e.id">
                      <button type="button" @click="addEntity(e.id)">{{ e.name !== e.id ? `${e.id} · ${e.name}` : e.id }}<span class="caption ent-type">{{ e.type }}</span></button></li>
                  </ul>
                  <div v-else-if="entitySearch.trim() && allowed" class="ent-list ent-none caption" data-testid="no-project-entity">No entity of {{ targetName }} matches.</div>
                </div>
                <button v-else type="button" class="add-link" data-testid="add-entity" @click="addingEntity = true"><Plus class="ico" aria-hidden="true" />Add entity</button>
              </div>
              <span class="helper">The text is about these entities, as well as any the topic names.<template v-if="target">
                Only entities of {{ targetName }} are offered: its members and documents, what they link to, and entities that belong to no project.</template></span>
            </div>
          </div>
          <div class="frow">
            <label class="flabel" for="f-project">Project</label>
            <div class="fcontrol">
              <div class="inline">
                <template v-if="target">
                  <ProjectChip :id="target" />
                  <span class="caption">{{ target === projectId ? 'from the project switcher' : '' }}</span>
                  <button type="button" class="btn ghost sm" @click="target = ''">Set to none (company level)</button>
                </template>
                <template v-else>
                  <StatusBadge status="company" />
                  <select id="f-project" v-model="target" class="select" :disabled="companyOnly" aria-label="Project">
                    <option value="">None (company level)</option>
                    <option v-for="p in projects.data.value ?? []" :key="p.id" :value="p.id">{{ p.name }}</option></select>
                </template>
              </div>
              <span v-if="template?.scope === 'company'" class="helper">The “{{ template.name }}” template is always company level.</span>
              <span v-else-if="audience === 'report'" class="helper">Annual report texts are always company level.</span>
              <span v-else-if="needsProject" class="helper err-text" data-testid="needs-project">The “{{ template?.name }}” template needs a project.</span>
              <span v-else class="helper">Company-level texts use none. Values in a project are taken in its scope.</span>
            </div>
          </div>
          <div class="frow">
            <span class="flabel">Length</span>
            <div class="fcontrol">
              <div class="segments" role="group" aria-label="Length" data-testid="length">
                <button v-for="l in LENGTHS" :key="l.key" type="button" :class="{ on: length === l.key }" :aria-pressed="length === l.key"
                  :data-testid="`length-${l.key}`" @click="length = l.key">{{ l.label }}</button>
              </div>
            </div>
          </div>
          <div class="frow">
            <label class="flabel" for="f-lang">Language</label>
            <div class="fcontrol">
              <select id="f-lang" class="select lang" disabled><option>English</option></select>
              <span class="helper">English only for now.</span>
            </div>
          </div>
        </div>
        <div v-if="error" class="err" role="alert">{{ error }}</div>
        <div class="form-foot">
          <button type="button" class="btn" @click="cancel">{{ t.common.cancel }}</button>
          <button type="submit" class="btn primary" :disabled="busy || !request.trim() || needsProject || !session.can('narrative')" data-testid="create-narrative">Create content plan</button>
        </div>
      </form>
      <aside class="card next">
        <div class="card-title">What happens next</div>
        <div v-for="(x, i) in NEXT" :key="i" class="next-item"><span class="next-num">{{ i + 1 }}</span><span>{{ x }}</span></div>
      </aside>
    </div>
  </div>

  <!-- S5a Narratives · List -->
  <div v-else class="page">
    <div class="title-row">
      <h1>{{ t.nav.narratives }}</h1>
      <span class="count">{{ countLine }}</span>
      <div class="actions">
        <button class="btn primary" :disabled="!session.can('narrative')" :title="session.can('narrative') ? undefined : session.whyNot('narrative', 'write narratives')" data-testid="new-narrative" @click="start">New narrative</button>
      </div>
    </div>
    <div class="filterbar">
      <label class="fb-search"><Search aria-hidden="true" /><input v-model="search" type="search" placeholder="Search title or topic" aria-label="Search narratives"></label>
      <select v-model="fStatus" class="fb-select" :class="{ set: fStatus }" aria-label="Status"><option value="">Status</option>
        <option v-for="s in ['draft', 'planned', 'drafted', 'in_review', 'changes_requested', 'approved', 'outdated']" :key="s" :value="s">{{ t.status[s] ?? s }}</option></select>
      <select v-model="fAudience" class="fb-select" :class="{ set: fAudience }" aria-label="Audience"><option value="">Audience</option>
        <option v-for="(l, k) in AUDIENCES" :key="k" :value="k">{{ l }}</option></select>
      <select v-model="fFlags" class="fb-select" :class="{ set: fFlags }" aria-label="Flags"><option value="">Flags</option>
        <option value="open">open flags</option><option value="overridden">overridden</option><option value="none">no flags</option></select>
      <button v-if="projectId" type="button" class="fb-chip" @click="setProject(null)">Project: {{ project?.name ?? projectId }}<X aria-hidden="true" /></button>
      <select v-else class="fb-select" aria-label="Project" value="" @change="pickProject">
        <option value="">Project: All</option>
        <option v-for="p in projects.data.value ?? []" :key="p.id" :value="p.id">Project: {{ p.name }}</option></select>
    </div>
    <QueryState :loading="q.isLoading.value" :error="q.error.value" :empty="!rows.length" @retry="q.refetch()"
      :empty-text="q.data.value?.length ? 'No narrative matches these filters.' : projectId ? 'No narratives for this project yet.' : 'No narratives yet.'"
      :empty-hint="q.data.value?.length ? 'Clear a filter or change the search.'
        : 'A narrative is written from traced figures and approved claims, then checked sentence by sentence and approved before export.'">
      <template v-if="!q.data.value?.length && session.can('narrative')" #empty-action>
        <button class="btn primary" @click="start">Start a narrative</button>
      </template>
      <!-- one item per narrative: title and audience; then status, flags, project, updated and the actions -->
      <ul class="nlist" data-testid="narrative-table" aria-label="Narratives">
        <li v-for="n in rows" :key="n.id" class="nrow" data-testid="narrative-row">
          <div class="line1">
            <RouterLink :to="{ name: 'narrative', params: { id: n.id } }" class="req-link" :title="`${n.request} (${n.id})`">{{ n.request }}</RouterLink>
            <span v-if="n.template_id" class="caption tpl" data-testid="template-line">{{ templateName(n.template_id) }}</span>
            <span class="aud"><span class="sr-only">Audience: </span>{{ AUDIENCES[n.audience] ?? n.audience }}</span>
          </div>
          <div class="line2">
            <StatusBadge :status="status(n)" plain />
            <span v-if="n.flags_open" class="status-text flag-open"><Flag aria-hidden="true" />{{ n.flags_open }} open</span>
            <span v-if="n.flags_overridden" class="status-text flag-over"><Flag aria-hidden="true" />{{ n.flags_overridden }} overridden</span>
            <span v-if="!n.flags_open && !n.flags_overridden" class="secondary">no sentence flags</span>
            <ProjectChip v-if="n.project_id" :id="n.project_id" /><StatusBadge v-else status="company" />
            <span class="secondary">Updated {{ formatDate(n.updated_at) }}<template v-if="n.approved_by"> · approved by {{ n.approved_by }}</template></span>
            <span class="row-actions">
              <RouterLink class="btn ghost sm" :to="{ name: 'narrative', params: { id: n.id } }" data-testid="open-narrative">Open</RouterLink>
              <a v-if="n.status === 'approved'" class="btn ghost sm" :href="`/api/narratives/${n.id}/export?format=pdf`">Export PDF</a>
              <AuditButton label="Remove" size="sm" variant="ghost" testid="remove-narrative" confirm-label="Remove narrative"
                :title="`Remove “${n.request}”?`" description="It disappears from the list and can no longer be edited. The removal and your reason are recorded in the audit log."
                :disabled="!canRemove(n)" :disabled-reason="n.status === 'approved' ? 'Only approvers can remove an approved narrative' : session.whyNot('narrative')"
                :action="r => remove(n, r)" />
            </span>
          </div>
        </li>
      </ul>
    </QueryState>
    <div class="hint"><Info aria-hidden="true" />“Outdated”: an approved narrative whose traces became stale; Regenerate shows what changed. Company-level narratives (for example the annual report) are listed under All projects.</div>
  </div>
</template>

<style scoped>
.ico { width: 16px; height: 16px; flex: none; }
.card { background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
/* list */
.nlist { list-style: none; margin: 0; padding: 0; background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
.nrow { padding: 10px var(--space-4); border-bottom: 1px solid var(--border-subtle); display: flex; flex-direction: column; gap: 6px; }
.nrow:last-child { border-bottom: 0; }
.nrow:hover { background: var(--bg-muted); }
.line1 { display: flex; align-items: baseline; gap: var(--space-2); min-width: 0; }
.req-link { min-width: 0; color: var(--text-primary); font-weight: var(--font-weight-semibold); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.req-link:hover { color: var(--text-link); }
.tpl { flex: none; }
.aud { margin-left: auto; flex: none; color: var(--text-secondary); font-size: var(--font-size-sm); }
.line2 { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2) var(--space-4); font-size: var(--font-size-sm); }
.row-actions { margin-left: auto; display: flex; gap: var(--space-1); align-items: center; }
.flag-open { color: var(--status-warning-fg); }
.flag-over { color: var(--text-tertiary); }
/* request page: form 816 + side 320 */
.request-body { display: grid; grid-template-columns: minmax(0, 816px) 320px; gap: var(--space-4); align-items: start; }
@media (max-width: 1200px) { .request-body { grid-template-columns: minmax(0, 1fr); } }
.fields { padding: 20px var(--space-6); display: flex; flex-direction: column; gap: 18px; }
/* field row: 120 px label column + control */
.frow { display: grid; grid-template-columns: 120px minmax(0, 1fr); gap: var(--space-4); align-items: start; }
.flabel { font-weight: var(--font-weight-semibold); line-height: 32px; }
.fcontrol { display: flex; flex-direction: column; gap: var(--space-1); }
.helper { font-size: var(--font-size-xs); line-height: 1.33; color: var(--text-tertiary); }
.inline { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; min-height: 32px; }
.fcontrol.inline { flex-direction: row; }
.wide { width: 100%; max-width: 521px; }
.topic { min-height: 36px; }
.lang { width: 200px; }
/* audience option cards */
.options { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-2); }
.option { position: relative; display: flex; gap: var(--space-2); align-items: flex-start; padding: 10px var(--space-3); border: 1px solid var(--border-default); border-radius: var(--radius-md); cursor: pointer; background: var(--bg-surface); }
.option.on { border: 2px solid var(--action-primary); padding: 9px 11px; background: var(--bg-selected); }
.option input { position: absolute; opacity: 0; pointer-events: none; }
.option:focus-within { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: 1px; }
.option .ico { margin-top: 2px; color: var(--icon-default); }
.opt-text { display: flex; flex-direction: column; }
.opt-label { font-weight: var(--font-weight-semibold); }
.opt-sub { font-size: var(--font-size-xs); line-height: 1.33; color: var(--text-tertiary); }
.add-link { display: inline-flex; align-items: center; gap: 4px; font: inherit; color: var(--text-link); background: none; border: 0; padding: 0; cursor: pointer; }
.add-link:disabled { color: var(--text-disabled); cursor: not-allowed; }
.add-link .ico { width: 14px; height: 14px; }
.segments { display: inline-flex; border: 1px solid var(--border-default); border-radius: var(--radius-sm); overflow: hidden; }
.segments button { font: inherit; padding: 6px var(--space-3); background: var(--bg-surface); border: 0; border-right: 1px solid var(--border-default); color: var(--text-disabled); cursor: not-allowed; }
.segments button:last-child { border-right: 0; }
.segments button { color: var(--text-primary); cursor: pointer; }
.segments button:hover { background: var(--bg-muted); }
.segments button.on { background: var(--bg-selected); color: var(--text-link); font-weight: var(--font-weight-semibold); }
.segments button:focus-visible { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: -2px; }
/* entity chips and search */
.ent-chip { display: inline-flex; align-items: center; gap: 4px; height: 24px; padding: 0 4px 0 6px; border: 1px solid var(--border-default); border-radius: var(--radius-sm); background: var(--bg-surface); font-size: var(--font-size-sm); }
.ent-chip .ico { width: 14px; height: 14px; color: var(--icon-default); }
.ent-x { display: inline-flex; padding: 2px; border: 0; background: none; color: var(--icon-default); cursor: pointer; border-radius: var(--radius-sm); }
.ent-x:hover { background: var(--bg-muted); }
.ent-x svg { width: 12px; height: 12px; }
.ent-search { position: relative; }
.ent-search .input { width: 240px; }
.ent-list { position: absolute; z-index: 5; top: calc(100% + 4px); left: 0; min-width: 280px; margin: 0; padding: 4px 0; list-style: none; background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-md); box-shadow: 0 4px 16px rgb(0 0 0 / 0.16); }
.ent-list button { display: block; width: 100%; text-align: left; font: inherit; padding: 6px var(--space-3); border: 0; background: none; cursor: pointer; color: var(--text-primary); }
.ent-list button:hover, .ent-list button:focus-visible { background: var(--bg-muted); }
.ent-type { margin-left: var(--space-2); }
.err-text { color: var(--status-error-fg); }
.form-foot { display: flex; justify-content: flex-end; gap: var(--space-2); padding: var(--space-3) var(--space-6); border-top: 1px solid var(--border-subtle); }
.err { margin: 0 var(--space-6) var(--space-3); padding: var(--space-2) var(--space-3); border: 1px solid var(--status-error-border); background: var(--status-error-bg); color: var(--status-error-fg); border-radius: var(--radius-sm); }
.next { padding: 14px var(--space-4) var(--space-4); display: flex; flex-direction: column; gap: 10px; }
.next-item { display: flex; gap: var(--space-2); align-items: flex-start; }
.next-num { width: 8px; flex: none; font-weight: var(--font-weight-semibold); }
.ent-none { padding: var(--space-2) var(--space-3); }
</style>
