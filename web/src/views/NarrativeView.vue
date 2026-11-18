<script setup lang="ts">
// Narrative workflow (plan 3.5, BP 5.7): request -> content plan review -> draft (streamed) -> submit for review ->
// the approver approves through the soft gate or requests changes (with a reason; the writer reworks and submits
// again) -> PDF export. Approved narratives are frozen; outdated ones say why. Review steps appear in the thread.
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Loader2, FileText, Flag, MessageSquare, Briefcase, CircleHelp, Repeat, History, Ban, Send, RotateCcw, CheckCircle2 } from 'lucide-vue-next'
import { get, post, stream } from '@/api/client'
import type { ConsistencyReport, Document, Narrative, NarrativeDraftEvent } from '@/api/types'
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
import AuditButton from '@/components/AuditButton.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import Banner from '@/components/Banner.vue'
import WorkflowSteps from '@/components/WorkflowSteps.vue'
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
    for await (const e of stream<NarrativeDraftEvent>(`/narratives/${id.value}/draft`, {})) {
      if (e.type === 'progress') progress.value = e.step === 'repair' ? 'Repairing numbers and sentences…' : 'Writing the draft from the plan…'
      else if (e.type === 'repair') progress.value = `Repairing ${e.problems.length} problem(s)…`
      else if (e.type === 'done') { set({ ...e.narrative, outdated: [] }); view.value = 'auto' }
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
// warnings card (S6a): values bound to project assumptions, assumptions or estimates, what-if values
const projectValues = computed(() => (n.value?.citations ?? []).filter(c => { const m = parseMarker(c.marker); return m?.kind === 'fact' && !!(m as { project: string | null }).project }))
const assumedValues = computed(() => (n.value?.citations ?? []).filter(c => ['assumption', 'estimated'].includes(c.qualifiers?.basis ?? '')))
const whatIfValues = computed(() => (n.value?.citations ?? []).filter(c => (c.qualifiers?.basis ?? '').includes('what_if')))

const comment = ref('')
async function addComment() {
  try { set({ ...(await post<Narrative>(`/narratives/${id.value}/comments`, { text: comment.value })), outdated: n.value?.outdated }); comment.value = '' }
  catch (e) { ui.fail(e) }
}

// review: submit (writer, optional note), request changes (approver, reason required); both written to the thread
async function submitForReview(note: string) {
  set({ ...(await post<Narrative>(`/narratives/${id.value}/submit`, { reason: note })), outdated: n.value?.outdated })
  qc.invalidateQueries({ queryKey: ['narratives'] })
  ui.toast('success', 'Submitted for review', 'The head of sustainability approves it or asks for changes.')
}
async function requestChanges(reason: string) {
  set({ ...(await post<Narrative>(`/narratives/${id.value}/request-changes`, { reason })), outdated: n.value?.outdated })
  qc.invalidateQueries({ queryKey: ['narratives'] })
  ui.toast('success', 'Changes requested', 'The writer sees your reason and submits again.')
}
const lastChanges = computed(() => [...(n.value?.comments ?? [])].reverse().find(c => c.kind === 'changes_requested'))
const KIND: Record<string, { icon: unknown; label: string }> = {
  comment: { icon: MessageSquare, label: '' }, submitted: { icon: Send, label: 'submitted for review' },
  changes_requested: { icon: RotateCcw, label: 'requested changes' }, approved: { icon: CheckCircle2, label: 'approved' },
}

const approving = ref(false)
function approved(next: Narrative) {
  approving.value = false
  set(next)
  ui.toast('success', 'Narrative approved')
  qc.invalidateQueries({ queryKey: ['audit'] })
}
const exportUrl = computed(() => `/api/narratives/${id.value}/export?format=pdf`)

// workflow (S5c–S6e): 1 Request · 2 Content plan · 3 Draft (also when changes were requested) · 4 Review and approve
// (in review) · 5 Export (approved)
const approver = computed(() => session.can('approve'))
const currentStep = computed(() => {
  const s = n.value?.status ?? 'created'
  if (s === 'approved') return 5
  if (showPlan.value) return 2
  if (s === 'in_review') return 4
  if (s === 'drafted' || s === 'changes_requested') return 3
  if (s === 'planned' || showPlan.value) return 2
  return 1
})
const title = computed(() => {
  const r = n.value?.request ?? ''
  return r.length > 90 ? `${r.slice(0, 88).trimEnd()}…` : r
})
const metaLine = computed(() => n.value ? `${n.value.id} · ${t.status[status.value] ?? (status.value === 'created' ? 'draft' : status.value)} · ${n.value.audience} audience` : '')
const words = computed(() => (n.value?.text ?? '').replace(/\{\{[^}]+\}\}|\[[^\]\n]+\]/g, ' ').split(/\s+/).filter(Boolean).length)
const overrides = computed(() => (consistency.value?.flags ?? []).filter(f => f.override))
// sources used, with the document status from the cached catalogue
const docs = useQuery({ queryKey: ['documents', {}], queryFn: () => get<Document[]>('/documents'), staleTime: 300_000 })
function docOf(s: string) { return docs.data.value?.find(d => d.id === s) }
const flagNote = (check: string) => (t.checks[check] ?? 'sentence check').toLowerCase()
</script>

<template>
  <div class="page">
    <QueryState :loading="q.isLoading.value" :error="q.error.value" @retry="q.refetch()">
      <template v-if="n">
        <!-- title row: title, "N-014 · draft · customer audience", project chip -->
        <div class="title-row">
          <h1 class="n-title" :title="n.request">{{ title }}</h1>
          <span class="count">{{ metaLine }}</span>
          <div class="actions"><ProjectChip v-if="n.project_id" :id="n.project_id" link /><StatusBadge v-else status="company" /></div>
        </div>
        <WorkflowSteps :current="currentStep" />

        <Banner v-if="working" type="info" data-testid="working">
          <span class="working"><Loader2 class="ico spin" aria-hidden="true" />{{ working === 'plan' ? 'Proposing a content plan with the local model. This can take a few minutes.' : progress }}</span>
        </Banner>

        <Banner v-if="n.status === 'approved' && !outdatedReasons.length" type="success" data-testid="approved-banner">
          Approved by {{ n.approved_by }} on {{ formatDate(n.approved_at, true) }}<template v-if="overrides.length"> with {{ overrides.length }} sentence-flag override{{ overrides.length === 1 ? '' : 's' }}</template>.
          Frozen with its {{ n.traces?.length ?? 0 }} trace id{{ (n.traces?.length ?? 0) === 1 ? '' : 's' }} and consistency report.
        </Banner>
        <Banner v-else-if="n.status === 'approved'" type="stale" data-testid="approved-banner" :action="canWrite ? 'Regenerate' : undefined"
          :action-disabled="!!working" @action="writeDraft">
          Approved by {{ n.approved_by }}, but the data changed since: {{ outdatedReasons.join('; ') }}.
        </Banner>

        <!-- 1. request, no plan yet -->
        <Banner v-if="n.status === 'in_review'" type="info" data-testid="review-banner">
          In review: submitted by {{ n.submitted_by }} on {{ formatDate(n.submitted_at ?? null, true) }}.
          <template v-if="approver">Approve it, or request changes with what should change.</template>
          <template v-else>The head of sustainability approves it or asks for changes. Editing the plan or regenerating takes it back to draft.</template>
        </Banner>
        <Banner v-else-if="n.status === 'changes_requested'" type="error" data-testid="review-banner">
          Changes requested by {{ lastChanges?.user }}<template v-if="lastChanges"> on {{ formatDate(lastChanges.at, true) }}</template>: “{{ lastChanges?.text }}”.
          Edit the plan or regenerate, then submit again.
        </Banner>
        <div v-if="n.status === 'created' && !working" class="card created">
          <p>No content plan yet. The plan lists the claims the text will make and the values each one uses, so they can be checked before any prose is written.</p>
          <div><button class="btn primary" :disabled="!canWrite" data-testid="propose-plan" @click="propose">Create content plan</button></div>
        </div>

        <!-- 2. content plan review (S5c) -->
        <PlanReview v-else-if="showPlan" :narrative="n" :can-edit="canWrite && !working" @saved="set" @draft="writeDraft" />

        <!-- 3–5. draft, review, approved (S6a, S6b, S6e) -->
        <div v-else-if="n.text" class="draft-body">
          <article class="card draft">
            <div class="draft-head">
              <span class="card-title">Draft</span>
              <span class="caption">{{ n.status === 'approved' ? 'approved' : 'generated' }} {{ formatDate(n.status === 'approved' ? n.approved_at : n.updated_at, true) }}  ·  {{ words }} words</span>
              <span class="spacer" />
              <button v-if="canWrite && n.status !== 'approved'" class="btn ghost" :disabled="!!working" data-testid="regenerate" @click="writeDraft">Regenerate with instructions</button>
            </div>
            <div class="prose-wrap">
              <CitedText :text="n.text" :citations="report" :consistency="consistency" :owner="n.id" from="narrative draft" />
              <div v-if="n.claim_check_error" class="flag-note" role="status" data-testid="claim-check-error"><Flag class="ico" aria-hidden="true" />
                <span>Claims were not checked in this draft ({{ n.claim_check_error }}). Regenerate to check them; sentences may make claims that are not in the claim register.</span></div>
              <!-- flag notes under the text: open flags and overrides -->
              <div v-if="openFlags.length || overrides.length" class="flag-notes" data-testid="open-flags">
                <div v-for="f in openFlags" :key="f.id" class="flag-note" :data-testid="f.check === 'claim' ? 'claim-flag' : undefined"><Flag class="ico" aria-hidden="true" />
                  <span v-if="f.check === 'claim'">{{ flagNote(f.check) }}: {{ f.message }}
                    <RouterLink v-if="f.facts?.[0]" :to="{ name: 'claims', query: { claim: f.facts[0] } }">Open {{ f.facts[0] }} in the claim register</RouterLink></span>
                  <span v-else>{{ f.check }} · {{ flagNote(f.check) }} ({{ f.message }}) · still open after the repair round.<template v-if="n.status !== 'approved'"> Edit the plan, regenerate, or submit; the approver must then give an override reason.</template></span></div>
                <div v-for="f in overrides" :key="f.id" class="flag-note over"><Flag class="ico" aria-hidden="true" />
                  <span>{{ f.check }} overridden by {{ f.override!.user }}: “{{ f.override!.reason }}”</span></div>
              </div>
              <!-- comments (S6b: chat icon, author · time, text) -->
              <div v-for="(c, i) in n.comments" :key="i" class="comment" :class="`k-${c.kind ?? 'comment'}`" data-testid="thread-entry">
                <component :is="KIND[c.kind ?? 'comment']?.icon ?? MessageSquare" class="ico" aria-hidden="true" />
                <div><div class="caption-strong">{{ [c.user, KIND[c.kind ?? 'comment']?.label].filter(Boolean).join(' ') }} · {{ formatDate(c.at, true) }}</div>
                  <div v-if="c.text">{{ c.text }}</div></div></div>
              <form v-if="n.status !== 'approved' && (canWrite || approver)" class="add-comment" @submit.prevent="addComment">
                <textarea v-model="comment" class="textarea" rows="1" placeholder="Comment on the draft" aria-label="Comment" data-testid="comment" />
                <button class="btn" type="submit" :disabled="!comment.trim()">Add comment</button>
              </form>
            </div>
            <div class="draft-foot">
              <template v-if="n.status === 'approved'">
                <label class="appendix" title="Not available yet: the PDF export has no appendix option">
                  <input type="checkbox" checked disabled>Include source appendix (sources, calculation steps, project assumptions)</label>
                <span class="spacer" />
                <a class="btn primary" :href="exportUrl" data-testid="export-pdf">Export PDF</a>
              </template>
              <!-- in review: the approver decides -->
              <template v-else-if="n.status === 'in_review' && approver">
                <a class="btn ghost" :href="exportUrl" data-testid="export-pdf">Export draft PDF</a>
                <span class="spacer" />
                <AuditButton label="Request changes" testid="request-changes" confirm-label="Send back"
                  title="Request changes" description="The writer sees your reason and submits the narrative again after reworking it."
                  placeholder="What should change? The writer sees this; it is stored in the audit log." :disabled="!!working" :action="requestChanges" />
                <button class="btn primary" :disabled="!!working" data-testid="approve" @click="approving = true">
                  Approve{{ openFlags.length ? ` (${openFlags.length} flag${openFlags.length > 1 ? 's' : ''})` : '' }}</button>
              </template>
              <template v-else-if="n.status === 'in_review'">
                <a class="btn ghost" :href="exportUrl" data-testid="export-pdf">Export draft PDF</a>
                <span class="spacer" />
                <span class="caption" data-testid="waiting-review">Waiting for the head of sustainability.</span>
              </template>
              <!-- draft, or changes requested: the writer submits -->
              <template v-else>
                <a class="btn ghost" :href="exportUrl" data-testid="export-pdf">Export draft PDF</a>
                <span class="spacer" />
                <button v-if="canWrite" class="btn" :disabled="!!working" @click="view = 'plan'">Back to content plan</button>
                <AuditButton v-if="canWrite" label="Submit for review" variant="primary" testid="submit-review" reason-optional confirm-label="Submit"
                  :title="n.status === 'changes_requested' ? 'Submit again for review' : 'Submit for review'"
                  :description="`The head of sustainability approves it or asks for changes.${openFlags.length ? ` ${openFlags.length} sentence flag${openFlags.length === 1 ? ' is' : 's are'} still open: the approver must give a reason to override each.` : ''}`"
                  placeholder="A note for the approver (optional)" :disabled="!!working" :action="submitForReview" />
                <span v-if="!canWrite" class="caption">Only the head of sustainability can approve, after the writer submits it.</span>
              </template>
            </div>
          </article>

          <aside class="side">
            <section class="card side-card">
              <div class="card-title">Warnings</div>
              <div class="w"><Flag class="ico" />Sentence flags: {{ openFlags.length ? `${openFlags.length} open (${[...new Set(openFlags.map(f => f.check))].join(', ')})` : overrides.length ? `${overrides.length} overridden (${overrides.map(f => f.check).join(', ')})` : 'none' }}</div>
              <div class="w"><Briefcase class="ico" />Project assumptions: {{ projectValues.length ? `${projectValues.length} value${projectValues.length === 1 ? '' : 's'} (${n.project_id})` : 'none' }}</div>
              <div class="w"><CircleHelp class="ico" />Assumptions: {{ assumedValues.length ? `${assumedValues.length} value${assumedValues.length === 1 ? '' : 's'} rest on assumptions or estimates` : 'none' }}</div>
              <div v-if="whatIfValues.length" class="w"><Repeat class="ico" />What-if values: {{ whatIfValues.length }}, not reported figures</div>
              <div class="w"><History class="ico" />Stale inputs: {{ outdatedReasons.length ? outdatedReasons.join('; ') : 'none' }}</div>
              <div v-for="r in n.removed ?? []" :key="r.claim" class="w"><Ban class="ico" />Removed a sentence with claim {{ r.claim }}: {{ r.reason }}</div>
            </section>
            <section class="card side-card">
              <div class="card-title">Sources used</div>
              <button v-for="s in sources" :key="s" type="button" class="source" @click="ev.open(`[${s}]`, 'narrative sources')">
                <FileText class="ico" aria-hidden="true" /><span class="src-name">{{ docOf(s)?.title ?? basename(s) }}</span>
                <StatusBadge v-if="docOf(s)" :status="docOf(s)!.status" /></button>
              <div v-if="!sources.length" class="muted">—</div>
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
.n-title { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 0 1 auto !important; }
.working { display: inline-flex; align-items: center; gap: var(--space-2); }
.card { background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
.created { padding: var(--space-4); max-width: 816px; display: flex; flex-direction: column; gap: var(--space-3); }
.draft-body { display: grid; grid-template-columns: minmax(0, 816px) 320px; gap: var(--space-4); align-items: start; }
@media (max-width: 1200px) { .draft-body { grid-template-columns: minmax(0, 1fr); } }
/* draft card: header 56 (padding 16 20), prose (padding 20 24), footer 56 */
.draft-head { display: flex; align-items: center; gap: var(--space-2); min-height: 56px; padding: var(--space-3) var(--space-4) var(--space-3) 20px; border-bottom: 1px solid var(--border-subtle); }
.prose-wrap { padding: 20px var(--space-6); display: flex; flex-direction: column; gap: var(--space-3); }
.flag-notes { display: flex; flex-direction: column; gap: var(--space-2); }
.flag-note { display: flex; gap: var(--space-2); align-items: flex-start; font-size: var(--font-size-xs); line-height: 1.33; color: var(--status-warning-fg); }
.flag-note .ico { width: 14px; height: 14px; }
.flag-note.over { color: var(--text-tertiary); }
.comment { display: flex; gap: var(--space-2); align-items: flex-start; max-width: 480px; padding: var(--space-2) var(--space-3); background: var(--status-warning-bg); border: 1px solid var(--status-warning-border); border-radius: var(--radius-md); }
.comment .ico { margin-top: 2px; color: var(--icon-default); }
.add-comment { display: flex; gap: var(--space-2); align-items: flex-start; }
.add-comment .textarea { min-height: 32px; height: 32px; padding: 5px var(--space-3); field-sizing: content; }
.draft-foot { display: flex; align-items: center; gap: var(--space-2); min-height: 56px; padding: var(--space-3) 20px; border-top: 1px solid var(--border-subtle); }
.appendix { display: inline-flex; align-items: center; gap: var(--space-2); color: var(--text-secondary); }
.side { display: flex; flex-direction: column; gap: var(--space-4); }
.side-card { padding: var(--space-3) var(--space-4); display: flex; flex-direction: column; gap: 10px; }
.w { display: flex; gap: var(--space-2); align-items: flex-start; }
.w .ico { margin-top: 2px; color: var(--icon-default); }
.source { display: flex; align-items: center; gap: 6px; font: inherit; color: var(--text-primary); background: none; border: 0; padding: 0; text-align: left; cursor: pointer; }
.source .ico { width: 14px; height: 14px; color: var(--icon-default); }
.src-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.source:hover .src-name { color: var(--text-link); text-decoration: underline; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.comment.k-submitted, .comment.k-approved { background: var(--status-info-bg); border-color: var(--status-info-border); }
.comment.k-changes_requested { background: var(--status-error-bg); border-color: var(--status-error-border); }
</style>
