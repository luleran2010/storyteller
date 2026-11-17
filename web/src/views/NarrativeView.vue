<script setup lang="ts">
// Narrative workflow (plan 3.5, BP 5.7): request -> content plan review -> draft (streamed) -> review and comments ->
// approve through the soft gate -> PDF export. Approved narratives are frozen; outdated ones say why.
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Download, MessageCircle, RefreshCw, CheckCircle2, AlertTriangle, Loader2, FileText, Flag, PenLine } from 'lucide-vue-next'
import { get, post, stream } from '@/api/client'
import type { ConsistencyReport, Narrative } from '@/api/types'
import { useCrumbs } from '@/composables/useCrumbs'
import { useEvidence } from '@/composables/useEvidence'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { basename, formatDate } from '@/lib/format'
import { narrativeReport } from '@/lib/narrativeCitations'
import { parseMarker } from '@/lib/markers'
import CitedText from '@/components/CitedText.vue'
import PlanReview from '@/components/PlanReview.vue'
import ApproveDialog from '@/components/ApproveDialog.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import { t } from '@/strings'

const route = useRoute()
const router = useRouter()
const qc = useQueryClient()
const session = useSession()
const ui = useUi()
const ev = useEvidence()
const id = computed(() => String(route.params.id))
const q = useQuery({ queryKey: computed(() => ['narrative', id.value]), queryFn: () => get<Narrative>(`/narratives/${id.value}`) })
const n = computed(() => q.data.value)
useCrumbs(() => [{ label: t.nav.narratives, to: { name: 'narratives' } }, { label: n.value?.request.slice(0, 60) ?? id.value }])

const AUDIENCES: Record<string, string> = { customer: 'Customer', report: 'Annual report / auditor', management: 'Management' }
const canWrite = computed(() => session.can('narrative'))
const outdatedReasons = computed(() => (Array.isArray(n.value?.outdated) ? n.value!.outdated as string[] : []))
const status = computed(() => (n.value?.status === 'approved' && outdatedReasons.value.length ? 'outdated' : n.value?.status ?? ''))
const view = ref<'auto' | 'plan'>('auto')
const showPlan = computed(() => n.value && (n.value.status === 'planned' || (view.value === 'plan' && n.value.status !== 'approved')))

function set(next: Narrative) {
  qc.setQueryData(['narrative', id.value], next)
  qc.invalidateQueries({ queryKey: ['narratives'] })
  qc.invalidateQueries({ queryKey: ['narrative', id.value] })
}

// -- plan ---------------------------------------------------------------------------------------------------------
const working = ref<null | 'plan' | 'draft'>(null)
const progress = ref('')
async function propose() {
  working.value = 'plan'
  try { set(await post<Narrative>(`/narratives/${id.value}/plan`)); view.value = 'plan' }
  catch (e) { ui.fail(e, 'Planning failed') } finally { working.value = null }
}
onMounted(async () => {
  await q.suspense()
  if (route.query.plan && n.value?.status === 'created' && canWrite.value) {
    const q2 = { ...route.query }; delete q2.plan; router.replace({ query: q2 })
    void propose()
  }
})

// -- draft (SSE) ----------------------------------------------------------------------------------------------------
async function writeDraft() {
  working.value = 'draft'
  progress.value = 'Writing the draft from the plan…'
  try {
    for await (const e of stream<{ type: string; step?: string; problems?: string[]; narrative?: Narrative; message?: string; consistency?: ConsistencyReport }>(`/narratives/${id.value}/draft`, {})) {
      if (e.type === 'progress') progress.value = e.step === 'repair' ? 'Repairing numbers and sentences…' : 'Writing the draft from the plan…'
      else if (e.type === 'repair') progress.value = `Repairing ${e.problems?.length ?? 0} problem(s)…`
      else if (e.type === 'done' && e.narrative) { set({ ...e.narrative, outdated: [] }); view.value = 'auto' }
      else if (e.type === 'error') ui.toast('error', 'Draft failed', e.message)
    }
  } catch (e) { ui.fail(e, 'Draft failed') } finally { working.value = null; progress.value = '' }
}

// -- review -------------------------------------------------------------------------------------------------------
const report = computed(() => (n.value?.text ? narrativeReport(n.value.text, n.value.citations) : null))
const consistency = computed<ConsistencyReport | null>(() => {
  const c = n.value?.consistency
  if (!c) return null
  const over = new Map((n.value?.overrides ?? []).map(o => [o.flag_id, o]))
  return { ...c, flags: c.flags.map(f => (f.override || !over.has(f.id) ? f : { ...f, override: { reason: over.get(f.id)!.reason, user: over.get(f.id)!.user, at: over.get(f.id)!.at } })) }
})
const openFlags = computed(() => (consistency.value?.flags ?? []).filter(f => !f.override))
const sources = computed(() => [...new Set((n.value?.citations ?? []).flatMap(c => c.sources ?? []))].sort())
const warnings = computed(() => {
  const w: { icon: unknown; text: string }[] = []
  const cits = n.value?.citations ?? []
  const pa = cits.filter(c => parseMarker(c.marker)?.kind === 'fact' && (parseMarker(c.marker) as { project: string | null }).project)
  if (pa.length) w.push({ icon: AlertTriangle, text: `${pa.length} value(s) are project assumptions of ${n.value?.project_id}.` })
  const assumed = cits.filter(c => ['assumption', 'estimated'].includes(c.qualifiers?.basis ?? ''))
  if (assumed.length) w.push({ icon: AlertTriangle, text: `${assumed.length} value(s) rest on assumptions or estimates.` })
  const whatIf = cits.filter(c => (c.qualifiers?.basis ?? '').includes('what_if'))
  if (whatIf.length) w.push({ icon: AlertTriangle, text: `${whatIf.length} value(s) come from what-if calculations, not reported figures.` })
  for (const r of outdatedReasons.value) w.push({ icon: AlertTriangle, text: r })
  if (openFlags.value.length) w.push({ icon: Flag, text: `${openFlags.value.length} sentence flag(s) are open.` })
  for (const r of n.value?.removed ?? []) w.push({ icon: AlertTriangle, text: `Removed a sentence with claim ${r.claim}: ${r.reason}` })
  return w
})

const comment = ref('')
async function addComment() {
  try { set({ ...(await post<Narrative>(`/narratives/${id.value}/comments`, { text: comment.value })), outdated: n.value?.outdated }); comment.value = '' }
  catch (e) { ui.fail(e) }
}

const approving = ref(false)
function approved(next: Narrative) {
  approving.value = false
  set(next)
  ui.toast('success', 'Narrative approved')
  qc.invalidateQueries({ queryKey: ['audit'] })
}
const exportUrl = computed(() => `/api/narratives/${id.value}/export?format=pdf`)
function askInChat() { router.push({ name: 'chat', query: { focus: `narrative:${id.value}`, ...(n.value?.project_id ? { project: n.value.project_id } : {}) } }) }

const steps = computed(() => {
  const s = n.value?.status ?? 'created'
  const order = ['created', 'planned', 'drafted', 'approved']
  const at = order.indexOf(s)
  return [['Request', 0], ['Content plan', 1], ['Draft and review', 2], ['Approved', 3]].map(([label, i]) => ({ label: String(label), done: at > Number(i) || s === 'approved', current: at === Number(i) }))
})
</script>

<template>
  <div class="page">
    <QueryState :loading="q.isLoading.value" :error="q.error.value" @retry="q.refetch()">
      <template v-if="n">
        <div class="page-header">
          <div class="title">
            <h1>{{ n.request }}</h1>
            <div class="row sub">
              <StatusBadge :status="status === 'created' ? 'draft' : status" />
              <span class="caption">{{ AUDIENCES[n.audience] ?? n.audience }}</span>
              <ProjectChip v-if="n.project_id" :id="n.project_id" link /><StatusBadge v-else status="company" />
              <span class="caption">created by {{ n.created_by }} · {{ formatDate(n.created_at, true) }}</span>
            </div>
          </div>
          <div class="row">
            <button class="btn" @click="askInChat"><MessageCircle class="ico" />Ask about this narrative</button>
            <a v-if="n.status === 'drafted' || n.status === 'approved'" class="btn" :href="exportUrl" data-testid="export-pdf"><Download class="ico" />Export PDF</a>
          </div>
        </div>

        <ol class="steps" aria-label="Workflow">
          <li v-for="s in steps" :key="s.label" :class="{ done: s.done, current: s.current }"><CheckCircle2 v-if="s.done" class="ico" />{{ s.label }}</li>
        </ol>

        <div v-if="working" class="banner tone-info row" role="status" data-testid="working">
          <Loader2 class="ico spin" />{{ working === 'plan' ? 'Proposing a content plan with the local model. This can take a few minutes.' : progress }}
        </div>

        <div v-if="n.status === 'approved'" class="banner row" :class="outdatedReasons.length ? 'tone-warning' : 'tone-success'" data-testid="approved-banner">
          <component :is="outdatedReasons.length ? AlertTriangle : CheckCircle2" class="ico" />
          <span v-if="!outdatedReasons.length">Approved by {{ n.approved_by }} on {{ formatDate(n.approved_at, true) }}. The text is frozen with the calculations it cites.</span>
          <span v-else>Approved by {{ n.approved_by }}, but the data changed since: {{ outdatedReasons.join('; ') }}.</span>
          <span class="spacer" />
          <button v-if="outdatedReasons.length && canWrite" class="btn sm" :disabled="!!working" @click="writeDraft"><RefreshCw class="ico" />Regenerate</button>
        </div>

        <!-- 1. request, no plan yet -->
        <div v-if="n.status === 'created' && !working" class="panel panel-pad stack">
          <p>No content plan yet. The plan lists the claims the text will make and the values each one uses, so they can be checked before any prose is written.</p>
          <div><button class="btn primary" :disabled="!canWrite" data-testid="propose-plan" @click="propose">Propose a content plan</button></div>
        </div>

        <!-- 2. content plan review -->
        <PlanReview v-else-if="showPlan" :narrative="n" :can-edit="canWrite && !working" @saved="set" @draft="writeDraft" />

        <!-- 3-5. draft, review, approved -->
        <div v-else-if="n.text" class="layout">
          <article class="panel doc">
            <CitedText :text="n.text" :citations="report" :consistency="consistency" :owner="n.id" from="narrative draft" />
            <div v-if="openFlags.length" class="caption note" data-testid="open-flags"><Flag class="ico" />{{ openFlags.length }} sentence flag(s) remain after the repair round. Hover or click the flag for the reason.</div>
          </article>
          <aside class="side stack">
            <section v-if="n.status !== 'approved'" class="panel panel-pad stack">
              <button v-if="session.can('approve')" class="btn primary" :disabled="!!working" data-testid="approve" @click="approving = true">
                <CheckCircle2 class="ico" />Approve{{ openFlags.length ? ` (${openFlags.length} flag${openFlags.length > 1 ? 's' : ''})` : '' }}</button>
              <div v-else class="caption">Only the head of sustainability can approve.</div>
              <div v-if="canWrite" class="row">
                <button class="btn sm" :disabled="!!working" @click="view = 'plan'"><PenLine class="ico" />Edit plan</button>
                <button class="btn sm" :disabled="!!working" data-testid="regenerate" @click="writeDraft"><RefreshCw class="ico" />Regenerate draft</button>
              </div>
            </section>
            <section v-if="warnings.length" class="panel panel-pad warn">
              <div class="section-label">Warnings</div>
              <div v-for="(w, i) in warnings" :key="i" class="row w"><component :is="w.icon" class="ico" /><span>{{ w.text }}</span></div>
            </section>
            <section v-if="n.overrides?.length" class="panel panel-pad">
              <div class="section-label">Sentence-flag overrides</div>
              <div v-for="o in n.overrides" :key="o.flag_id" class="ov"><span class="label">{{ o.check ?? o.flag_id }}</span> {{ o.reason }}
                <div class="caption">{{ o.user }} · {{ formatDate(o.at, true) }}</div></div>
            </section>
            <section class="panel panel-pad">
              <div class="section-label">Sources ({{ sources.length }})</div>
              <button v-for="s in sources" :key="s" class="btn link sm src" @click="ev.open(`[${s}]`, 'narrative sources')"><FileText class="ico" />{{ basename(s) }}</button>
            </section>
            <section class="panel panel-pad stack">
              <div class="section-label">Comments</div>
              <div v-for="(c, i) in n.comments" :key="i" class="comment"><span class="label">{{ c.user }}</span> <span class="caption">{{ formatDate(c.at, true) }}</span><div>{{ c.text }}</div></div>
              <form v-if="canWrite || session.can('approve')" class="stack" @submit.prevent="addComment">
                <textarea v-model="comment" class="textarea" rows="2" placeholder="Comment on the draft" aria-label="Comment" data-testid="comment" />
                <div><button class="btn sm" type="submit" :disabled="!comment.trim()">Add comment</button></div>
              </form>
            </section>
          </aside>
        </div>
        <ApproveDialog v-if="approving" :narrative="n" @close="approving = false" @approved="approved" />
      </template>
    </QueryState>
  </div>
</template>

<style scoped>
.ico { width: 16px; height: 16px; flex: none; }
.title { max-width: 900px; }
.title h1 { font-size: var(--font-size-xl); }
.sub { margin-top: var(--space-2); }
.steps { list-style: none; display: flex; gap: var(--space-2); padding: 0; margin: 0 0 var(--space-4); }
.steps li { display: flex; align-items: center; gap: var(--space-1); padding: var(--space-1) var(--space-3); border-radius: var(--radius-full); background: var(--bg-muted); color: var(--text-tertiary); font-size: var(--font-size-xs); font-weight: 600; }
.steps li.done { color: var(--status-success-fg); background: var(--status-success-bg); }
.steps li.current { color: var(--text-on-action); background: var(--action-primary); }
.banner { padding: var(--space-2) var(--space-3); border: 1px solid; border-radius: var(--radius-md); margin-bottom: var(--space-4); gap: var(--space-2); }
.layout { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: var(--space-4); align-items: start; }
@media (max-width: 1200px) { .layout { grid-template-columns: minmax(0, 1fr); } }
.doc { padding: var(--space-6) var(--space-8); }
.note { display: flex; align-items: center; gap: var(--space-2); margin-top: var(--space-3); }
.warn { border-color: var(--status-warning-border); }
.w { align-items: flex-start; flex-wrap: nowrap; gap: var(--space-2); font-size: var(--font-size-xs); margin-top: var(--space-1); }
.src { display: flex; height: auto; padding: 2px 0; }
.ov { font-size: var(--font-size-xs); margin-top: var(--space-2); }
.comment { font-size: var(--font-size-xs); border-bottom: 1px solid var(--border-subtle); padding-bottom: var(--space-2); }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
