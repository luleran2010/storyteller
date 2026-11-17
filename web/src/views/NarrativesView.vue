<script setup lang="ts">
// Narratives (plan 3.5). S5a list: title row with count and "New narrative", filters, table Title · Audience · Status ·
// Sentence flags · Project · Updated · action, and the "Outdated" note. S5b request (?new=1, also pre-filled from the
// chat hand-off ?request=...): a page with the workflow steps, the request form and "What happens next".
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Flag, Search, X, Info, Users, FileText, BarChart3, Plus } from 'lucide-vue-next'
import { get, post } from '@/api/client'
import type { Narrative, NarrativeRow } from '@/api/types'
import { useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useSession } from '@/stores/session'
import { formatDate } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import WorkflowSteps from '@/components/WorkflowSteps.vue'
import { t } from '@/strings'

const route = useRoute()
const router = useRouter()
const qc = useQueryClient()
const session = useSession()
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
const search = ref('')
const fStatus = ref('')
const fAudience = ref('')
const fFlags = ref('')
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
function openRow(n: NarrativeRow) { router.push({ name: 'narrative', params: { id: n.id } }) }
function pickProject(e: Event) { const v = (e.target as HTMLSelectElement).value; setProject(v || null) }

// -- request (plan 3.5 step 1, S5b) -------------------------------------------------------------------------------
const request = ref('')
const audience = ref('customer')
const target = ref<string>('')
const busy = ref(false)
const error = ref('')
const AUDIENCE_CARDS = [
  { key: 'customer', label: 'Customer', sub: 'Their own figures: Scope 1, FuelEU balance, fuel use', icon: Users },
  { key: 'report', label: 'Report / auditor', sub: 'Method, boundary, assumptions, uncertainty', icon: FileText },
  { key: 'management', label: 'Management', sub: 'Headline, change, risk', icon: BarChart3 },
]
// the annual report is always company level (plan 3.5, rule 6)
watch(audience, a => { if (a === 'report') target.value = '' })
watch(requesting, v => {
  if (v) {
    request.value = typeof route.query.request === 'string' ? route.query.request : ''
    target.value = projectId.value ?? ''
    error.value = ''
  }
}, { immediate: true })
function start() { router.push({ query: { ...route.query, new: '1' } }) }
function cancel() { const q2 = { ...route.query }; delete q2.new; delete q2.request; router.replace({ query: q2 }) }
async function create() {
  busy.value = true; error.value = ''
  try {
    const n = await post<Narrative>('/narratives', { request: request.value, audience: audience.value, project: target.value || null })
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
              <select id="f-template" class="select wide" disabled><option>No templates yet</option></select>
              <span class="helper">Templates come from the company profile; not available yet.</span>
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
            <div class="fcontrol inline">
              <button type="button" class="add-link" disabled title="Not available yet: the request takes no entities"><Plus class="ico" aria-hidden="true" />Add entity</button>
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
                  <select id="f-project" v-model="target" class="select" :disabled="audience === 'report'" aria-label="Project">
                    <option value="">None (company level)</option>
                    <option v-for="p in projects.data.value ?? []" :key="p.id" :value="p.id">{{ p.name }}</option></select>
                </template>
              </div>
              <span v-if="audience === 'report'" class="helper">Annual report texts are always company level.</span>
              <span v-else class="helper">Company-level texts use none. Values in a project are taken in its scope, including its project assumptions.</span>
            </div>
          </div>
          <div class="frow">
            <span class="flabel">Length</span>
            <div class="fcontrol">
              <div class="segments" title="Not available yet: the request takes no length">
                <button type="button" disabled>Short · about 150 words</button><button type="button" disabled>Medium · about 300</button><button type="button" disabled>Long · about 600</button>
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
          <button type="submit" class="btn primary" :disabled="busy || !request.trim() || !session.can('narrative')" data-testid="create-narrative">Create content plan</button>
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
        <button class="btn primary" :disabled="!session.can('narrative')" :title="session.can('narrative') ? undefined : t.common.notAllowed" data-testid="new-narrative" @click="start">New narrative</button>
      </div>
    </div>
    <div class="filterbar">
      <label class="fb-search"><Search aria-hidden="true" /><input v-model="search" type="search" placeholder="Search title or topic" aria-label="Search narratives"></label>
      <select v-model="fStatus" class="fb-select" :class="{ set: fStatus }" aria-label="Status"><option value="">Status</option>
        <option v-for="s in ['draft', 'planned', 'drafted', 'approved', 'outdated']" :key="s" :value="s">{{ t.status[s] ?? s }}</option></select>
      <select v-model="fAudience" class="fb-select" :class="{ set: fAudience }" aria-label="Audience"><option value="">Audience</option>
        <option v-for="(l, k) in AUDIENCES" :key="k" :value="k">{{ l }}</option></select>
      <select v-model="fFlags" class="fb-select" :class="{ set: fFlags }" aria-label="Flags"><option value="">Flags</option>
        <option value="open">open flags</option><option value="overridden">overridden</option><option value="none">no flags</option></select>
      <button v-if="projectId" type="button" class="fb-chip" @click="setProject(null)">Project: {{ project?.name ?? projectId }}<X aria-hidden="true" /></button>
      <select v-else class="fb-select" aria-label="Project" value="" @change="pickProject">
        <option value="">Project: All</option>
        <option v-for="p in projects.data.value ?? []" :key="p.id" :value="p.id">Project: {{ p.name }}</option></select>
    </div>
    <QueryState :loading="q.isLoading.value" :error="q.error.value" :empty="!rows.length" empty-text="No narratives yet." @retry="q.refetch()">
      <div class="table-wrap">
        <table class="data" data-testid="narrative-table">
          <thead><tr><th>Title</th><th>Audience</th><th>Status</th><th>Sentence flags</th><th>Project</th><th>Updated</th><th class="actions"><span class="sr-only">Action</span></th></tr></thead>
          <tbody>
            <tr v-for="n in rows" :key="n.id" class="clickable" tabindex="0" @click="openRow(n)" @keydown.enter="openRow(n)">
              <td class="req"><RouterLink :to="{ name: 'narrative', params: { id: n.id } }" class="req-link" :title="n.request" @click.stop>{{ n.request }}</RouterLink>
                <div class="caption">{{ n.id }}</div></td>
              <td class="secondary">{{ AUDIENCES[n.audience] ?? n.audience }}</td>
              <td><StatusBadge :status="status(n)" plain /></td>
              <td>
                <span v-if="n.flags_open" class="status-text flag-open"><Flag />{{ n.flags_open }} open</span>
                <span v-if="n.flags_overridden" class="status-text flag-over"><Flag />{{ n.flags_overridden }} overridden</span>
                <span v-if="!n.flags_open && !n.flags_overridden" class="secondary">—</span>
              </td>
              <td><ProjectChip v-if="n.project_id" :id="n.project_id" /><StatusBadge v-else status="company" /></td>
              <td><div class="secondary">{{ formatDate(n.updated_at) }}</div><div v-if="n.approved_by" class="caption">{{ n.approved_by }}</div></td>
              <td class="actions">
                <a v-if="n.status === 'approved'" class="btn ghost" :href="`/api/narratives/${n.id}/export?format=pdf`" @click.stop>Export PDF</a>
                <RouterLink v-else class="btn ghost" :to="{ name: 'narrative', params: { id: n.id } }" @click.stop>Open</RouterLink>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>
    <div class="hint"><Info aria-hidden="true" />“Outdated”: an approved narrative whose traces became stale; Regenerate shows what changed. Company-level narratives (for example the annual report) are listed under All projects.</div>
  </div>
</template>

<style scoped>
.ico { width: 16px; height: 16px; flex: none; }
.card { background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
/* list */
.req { max-width: 420px; }
.req-link { display: block; color: var(--text-primary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.req-link:hover { color: var(--text-link); }
td.actions { width: 120px; }
.flag-open { color: var(--status-warning-fg); }
.flag-over { color: var(--text-tertiary); margin-left: var(--space-2); }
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
.form-foot { display: flex; justify-content: flex-end; gap: var(--space-2); padding: var(--space-3) var(--space-6); border-top: 1px solid var(--border-subtle); }
.err { margin: 0 var(--space-6) var(--space-3); padding: var(--space-2) var(--space-3); border: 1px solid var(--status-error-border); background: var(--status-error-bg); color: var(--status-error-fg); border-radius: var(--radius-sm); }
.next { padding: 14px var(--space-4) var(--space-4); display: flex; flex-direction: column; gap: 10px; }
.next-item { display: flex; gap: var(--space-2); align-items: flex-start; }
.next-num { width: 8px; flex: none; font-weight: var(--font-weight-semibold); }
</style>
