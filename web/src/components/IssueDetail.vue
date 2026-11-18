<script setup lang="ts">
// Issue detail (plan 3.3): competing values side by side with their evidence, the applied rule, affected
// calculations, and the actions for the issue type. Every action carries a reason and an audit entry (rule 3);
// an override marks dependent traces stale and offers "recompute now".
import { computed, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { FileText, ArrowLeftRight, AlertCircle, CalendarX, Clock, Ban, Info, CheckCircle2, User, ShieldCheck, LineChart } from 'lucide-vue-next'
import { get, post } from '@/api/client'
import type { Evidence, EvidenceFact, Issue, TraceRow } from '@/api/types'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { useEvidence } from '@/composables/useEvidence'
import { basename, formatDate, formatValue, humanize } from '@/lib/format'
import { docPath } from '@/router'
import ReasonField from './ReasonField.vue'
import EvidenceItem from './EvidenceItem.vue'
import Banner from './Banner.vue'
import StatusBadge from './StatusBadge.vue'
import ValueCell from './ValueCell.vue'
import ProjectChip from './ProjectChip.vue'
import QueryState from './QueryState.vue'
import { t } from '@/strings'

const props = defineProps<{ id: string }>()
const session = useSession()
const ui = useUi()
const qc = useQueryClient()
const ev = useEvidence()

type Detail = Issue & { affected_traces: TraceRow[]; resolution?: string | null; resolved_by?: string | null; resolved_at?: string | null }
const q = useQuery({ queryKey: computed(() => ['issue', props.id]), queryFn: () => get<Detail>(`/issues/${encodeURIComponent(props.id)}`) })
const issue = computed(() => q.data.value)
const details = computed<Record<string, unknown>>(() => { try { return JSON.parse(issue.value?.details_json ?? '{}') } catch { return {} } })
const fact = useQuery({
  queryKey: computed(() => ['fact', issue.value?.fact_key, issue.value?.project_id ?? null]),
  enabled: computed(() => !!issue.value?.fact_key && !issue.value.fact_key.startsWith('claim.')),
  queryFn: () => get<EvidenceFact>(`/facts/${issue.value!.fact_key}`, issue.value!.project_id ? { project: issue.value!.project_id } : {}),
  retry: false,
})

interface Candidate { value: string; unit: string | null; doc: string; quote?: string; role: 'winner' | 'competing' | 'implausible'; status?: string; reason?: string }
const candidates = computed<Candidate[]>(() => {
  const d = details.value as { winner?: Candidate; competing?: Candidate[]; value?: string; unit?: string; doc?: string; used?: { value: string; doc: string } }
  const f = fact.data.value
  const out: Candidate[] = []
  if (issue.value?.type === 'conflict' && d.winner) {
    const winEv = f?.evidence?.[0]
    out.push({ ...d.winner, role: 'winner', quote: winEv?.quote ?? undefined, status: winEv?.status })
    for (const c of d.competing ?? []) {
      const alt = f?.alternatives?.find(a => a.evidence?.source === c.doc)
      out.push({ ...c, role: 'competing', status: alt?.evidence?.status, reason: alt?.reason })
    }
  } else if (issue.value?.type === 'plausibility' && d.value) {
    if (d.used) out.push({ value: d.used.value, unit: d.unit ?? null, doc: d.used.doc, role: 'winner', status: f?.evidence?.[0]?.status, quote: f?.evidence?.[0]?.quote ?? undefined })
    out.push({ value: d.value, unit: d.unit ?? null, doc: d.doc ?? '', role: 'implausible', reason: String((details.value as { diagnosis?: string }).diagnosis ?? '') })
  }
  return out
})
const converted = computed(() => /would be ([\d.,]+)/.exec(String(details.value.diagnosis ?? ''))?.[1] ?? null)

// -- actions ------------------------------------------------------------------------------------------------------
const justStale = ref<string[]>([])
// stale traces among the affected ones (survives navigation), plus those the last override just reported
const stale = computed(() => [...new Set([...justStale.value,
  ...(issue.value?.affected_traces ?? []).filter(tr => tr.status === 'stale').map(tr => tr.trace_id)])])
function refresh() {
  for (const k of ['issues', 'issue', 'calcs', 'calc', 'calc-row', 'fact', 'evidence', 'overview', 'audit', 'company-facts']) qc.invalidateQueries({ queryKey: [k] })
}
async function resolve(resolution: string) {
  await post(`/issues/${encodeURIComponent(props.id)}/resolve`, { resolution })
  refresh()
  ui.toast('success', 'Issue resolved')
}
async function override(value: string, unit: string | null, reason: string, label: string) {
  const key = issue.value!.fact_key!
  const r = await post<{ stale: string[] }>(`/facts/${key}/override`, { value, unit, reason, project: issue.value!.project_id })
  justStale.value = r.stale
  await post(`/issues/${encodeURIComponent(props.id)}/resolve`, { resolution: `${label}: ${formatValue(value, unit)}. ${reason}` })
  refresh()
  ui.toast('success', `Override saved; ${r.stale.length} calculation(s) are now stale`)
}
const recomputing = ref(false)
async function recompute() {
  recomputing.value = true
  try {
    const r = await post<{ recomputed: { old: string; new: string }[]; failed: { old: string; error: string }[] }>('/calcs/recompute', { trace_ids: stale.value })
    justStale.value = []
    refresh()
    ui.toast(r.failed.length ? 'error' : 'success', `Recomputed ${r.recomputed.length} calculation(s)`, r.failed.map(f => `${f.old}: ${f.error}`).join('\n') || undefined)
  } catch (e) { ui.fail(e) } finally { recomputing.value = false }
}
const canAct = computed(() => session.can('override') && issue.value?.status === 'open')
const noPerm = computed(() => (issue.value?.status !== 'open' ? 'This issue is resolved' : t.common.notAllowed))

// -- presentation (S8a detail) ---------------------------------------------------------------------------------------
const TYPE: Record<string, { label: string; icon: unknown; tone: string }> = {
  conflict: { label: 'Conflict', icon: ArrowLeftRight, tone: 'error' },
  plausibility: { label: 'Plausibility', icon: AlertCircle, tone: 'warning' },
  coverage: { label: 'Coverage gap', icon: CalendarX, tone: 'warning' },
  expired_source: { label: 'Expired source', icon: Clock, tone: 'warning' },
  unsupported_claim: { label: 'Unapproved claim', icon: Ban, tone: 'error' },
  missing_context: { label: 'Missing context', icon: Info, tone: 'neutral' },
}
const typeInfo = computed(() => TYPE[issue.value?.type ?? ''] ?? { label: humanize(issue.value?.type ?? ''), icon: Info, tone: 'neutral' })
const heading = computed(() => {
  const i = issue.value
  if (!i) return ''
  const attr = i.fact_key ? humanize(i.fact_key.split('.').slice(-1)[0]) : null
  return [i.entity_id, attr].filter(Boolean).join('  ·  ') || i.summary
})
const metaLine = computed(() => {
  const i = issue.value
  if (!i) return ''
  return [i.fact_key, i.project_id ? `project ${i.project_id}` : 'company level', i.status === 'open' ? `open since ${formatDate(i.created_at)}` : null].filter(Boolean).join('  ·  ')
})
const factMarker = computed(() => (issue.value?.fact_key ? `{{fact:${issue.value.project_id ? `${issue.value.project_id}/` : ''}${issue.value.fact_key}}}` : null))
/** marker of a competing value: the matching rejected alternative of the fact ({{fact:key~N}}, 1-based) */
function altMarker(c: Candidate) {
  const i = fact.data.value?.alternatives?.findIndex(a => a.evidence?.source === c.doc) ?? -1
  return i >= 0 && factMarker.value ? factMarker.value.replace(/\}\}$/, `~${i + 1}}}`) : null
}
function evidenceOf(c: Candidate): Evidence {
  return { source: c.doc, status: (c.status as Evidence['status']) ?? 'unknown', quote: c.quote ?? null }
}
const headlineTraces = computed(() => (issue.value?.affected_traces ?? []).filter(tr => tr.scenario !== 'what_if'))

// -- decision: one choice, one reason, "Save decision" (every action carries a reason and an audit entry) ---------------
interface Option { key: string; label: string; disabled?: boolean; title?: string; run?: (reason: string) => Promise<void> }
const options = computed<Option[]>(() => {
  const i = issue.value
  if (!i) return []
  const out: Option[] = []
  if (i.type === 'conflict') {
    const w = candidates.value.find(c => c.role === 'winner')
    out.push({ key: 'winner', label: `Accept rule winner${w ? ` (${basename(w.doc)})` : ''}`,
      run: r => resolve(`Accepted rule winner${w ? ` ${formatValue(w.value, w.unit)}` : ''}. ${r}`) })
    candidates.value.filter(c => c.role === 'competing').forEach((c, k) => out.push({ key: `cand-${k}`, label: `Choose ${basename(c.doc)} value`,
      run: r => override(c.value, c.unit, r, `Chose ${basename(c.doc)}`) }))
    out.push({ key: 'contact', label: 'Needs supplier contact', disabled: true, title: 'Not available yet: the API has no way to keep an issue open with a status such as "needs supplier contact"' })
  } else if (i.type === 'plausibility') {
    if (converted.value) out.push({ key: 'convert', label: `Accept diagnosis (convert to ${converted.value} ${details.value.unit ?? ''})`,
      run: r => override(converted.value!.replace(/,/g, ''), String(details.value.unit ?? ''), r, 'Accepted unit diagnosis') })
    out.push({ key: 'reject', label: 'Reject value', run: r => resolve(`Rejected implausible value. ${r}`) })
  } else if (i.type === 'coverage') {
    out.push({ key: 'ack', label: 'Acknowledge with explanation', run: r => resolve(`Acknowledged: ${r}`) })
  } else if (i.type === 'unsupported_claim') {
    out.push({ key: 'handled', label: 'Mark as handled', run: r => resolve(r) })
  } else {
    out.push({ key: 'resolve', label: 'Resolve', run: r => resolve(r) })
  }
  return out
})
const choice = ref('')
watch(options, o => { if (!o.some(x => x.key === choice.value)) choice.value = o.find(x => !x.disabled)?.key ?? '' }, { immediate: true })
const reason = ref('')
const reasonError = ref('')
const saving = ref(false)
async function save() {
  const opt = options.value.find(o => o.key === choice.value)
  if (!opt?.run) return
  if (!reason.value.trim()) { reasonError.value = t.common.reasonRequired; return }
  saving.value = true; reasonError.value = ''
  try { await opt.run(reason.value.trim()); reason.value = '' } catch (e) { reasonError.value = (e as Error).message } finally { saving.value = false }
}
const decisionNote = computed(() => {
  if (issue.value?.type === 'conflict') return `Accepting the rule winner keeps the value, so no trace becomes stale. Choosing another value creates an override and marks the ${issue.value.affected_traces.length} trace${issue.value.affected_traces.length === 1 ? '' : 's'} stale.`
  if (issue.value?.type === 'plausibility') return 'Converting creates an override and marks dependent traces stale. Rejecting keeps the value now in use.'
  return 'The decision and its reason are written to the audit log.'
})
</script>

<template>
  <QueryState :loading="q.isLoading.value" :error="q.error.value" @retry="q.refetch()">
    <div v-if="issue" class="detail" data-testid="issue-detail">
      <!-- detail header: status + "<entity> · <attribute>", meta line -->
      <div class="d-head">
        <span class="status-text" :class="`fg-${typeInfo.tone}`"><component :is="typeInfo.icon" aria-hidden="true" />{{ typeInfo.label }}</span>
        <h2 class="d-title">{{ heading }}</h2>
        <ProjectChip v-if="issue.project_id" :id="issue.project_id" />
      </div>
      <div class="caption meta">{{ metaLine }}</div>
      <p class="summary">{{ issue.summary }}</p>

      <div v-if="issue.status !== 'open'" class="resolved">
        <div class="label">Resolved by {{ issue.resolved_by }} · {{ formatDate(issue.resolved_at, true) }}</div>
        <div>{{ issue.resolution }}</div>
      </div>

      <!-- competing values side by side, each with its evidence -->
      <section v-if="candidates.length">
        <h3 class="sec">{{ issue.type === 'conflict' ? 'Competing values' : 'Values' }}</h3>
        <div class="values">
          <div v-for="(c, i) in candidates" :key="i" class="value" data-testid="candidate">
            <div class="value-row">
              <ValueCell v-if="c.role === 'winner'" :value="c.value" :unit="c.unit" :marker="factMarker" from="data issue" />
              <ValueCell v-else-if="altMarker(c)" :value="c.value" :unit="c.unit" :marker="altMarker(c)" status="unverified" from="data issue" />
              <span v-else class="cite st-unverified">{{ formatValue(c.value, c.unit) }}</span>
              <span v-if="c.role === 'winner'" class="status-text fg-success"><CheckCircle2 aria-hidden="true" />rule winner</span>
              <span v-else-if="c.role === 'implausible'" class="status-text fg-error"><AlertCircle aria-hidden="true" />implausible</span>
              <span v-else class="status-text muted"><User aria-hidden="true" />competing</span>
            </div>
            <EvidenceItem v-if="c.doc" :evidence="evidenceOf(c)" :rejection="c.role !== 'winner' ? c.reason : null" @open="m => ev.open(m, 'data issue')" />
          </div>
        </div>
      </section>

      <section v-if="fact.data.value?.rule">
        <h3 class="sec">Source rule applied</h3>
        <div class="rule"><ShieldCheck class="ico" aria-hidden="true" /><div><div class="label">{{ fact.data.value.rule }}</div>
          <div class="caption">The profile's source rule for {{ issue.fact_key }} decides which value wins.</div></div></div>
      </section>

      <!-- other issue types: their facts -->
      <section v-if="issue.type === 'coverage'">
        <h3 class="sec">Coverage</h3>
        <div>{{ details.present }} of {{ details.expected }} expected periods present. Missing: {{ (details.missing as string[] ?? []).join(', ') }}</div>
        <button v-if="details.doc" class="btn link sm doc" @click="ev.open(`[${details.doc}]`, 'data issue')"><FileText class="ico" />{{ basename(String(details.doc)) }}</button>
      </section>
      <section v-if="issue.type === 'missing_context' || issue.type === 'unsupported_claim'">
        <h3 class="sec">Where it was found</h3>
        <blockquote v-if="details.quote">“{{ details.quote }}”</blockquote>
        <div v-if="details.confirmed_by" class="caption" data-testid="claim-confirmed-by">{{ details.confirmed_by }} confirmed with Find claims that this sentence makes the claim.</div>
        <div v-if="details.missing_columns" class="caption">Missing columns: {{ (details.missing_columns as string[]).join(', ') }}</div>
        <div class="row">
          <RouterLink v-if="details.doc" :to="{ path: docPath(String(details.doc)), query: details.quote ? { quote: String(details.quote) } : {} }">Open {{ basename(String(details.doc)) }}</RouterLink>
          <RouterLink v-if="details.claim" :to="{ name: 'claims', query: { claim: String(details.claim) } }">Claim {{ details.claim }} in the register</RouterLink>
        </div>
      </section>

      <section v-if="issue.affected_traces.length" data-testid="affected">
        <h3 class="sec">Affected calculations  ·  {{ headlineTraces.length }} headline trace{{ headlineTraces.length === 1 ? '' : 's' }}</h3>
        <div class="affected">
          <RouterLink v-for="tr in issue.affected_traces" :key="tr.trace_id" class="trace-chip" :to="{ name: 'calc', params: { id: tr.trace_id } }"
            :title="Object.values(tr.params).map(v => Array.isArray(v) ? v.join('+') : v).join(', ')">
            <LineChart class="ico" aria-hidden="true" />{{ tr.module }} · {{ Object.values(tr.params).map(v => Array.isArray(v) ? v.join('+') : v).join(', ') || tr.trace_id.split(':')[1] }}
            <StatusBadge v-if="tr.status !== 'current'" :status="tr.status" />
            <StatusBadge v-if="tr.scenario === 'what_if'" status="what_if" />
          </RouterLink>
        </div>
      </section>

      <Banner v-if="stale.length" type="stale" data-testid="stale-banner">
        {{ stale.length }} dependent calculation{{ stale.length === 1 ? ' is' : 's are' }} now stale.
        <template #action><button class="b-link" :disabled="recomputing || !session.can('calc')" data-testid="recompute" @click="recompute">Recompute now</button></template>
      </Banner>

      <!-- decision -->
      <section v-if="issue.status === 'open'" class="decision">
        <h3 class="sec">Decision</h3>
        <div class="options" role="radiogroup" aria-label="Decision">
          <label v-for="o in options" :key="o.key" class="option" :class="{ off: o.disabled || !canAct }" :title="o.disabled ? o.title : !canAct ? noPerm : undefined">
            <input v-model="choice" type="radio" name="decision" :value="o.key" :disabled="o.disabled || !canAct">{{ o.label }}</label>
        </div>
        <ReasonField v-model="reason" :error="reasonError" testid="audit-reason" :disabled="!canAct" />
        <div class="d-foot">
          <span class="caption note">{{ decisionNote }}</span>
          <button class="btn" type="button" :disabled="!reason" @click="reason = ''; reasonError = ''">{{ t.common.cancel }}</button>
          <button class="btn primary" type="button" :disabled="!canAct || saving || !options.find(o => o.key === choice)?.run" :title="!canAct ? noPerm : undefined"
            data-testid="audit-confirm" @click="save">Save decision</button>
        </div>
      </section>
    </div>
  </QueryState>
</template>

<style scoped>
.detail { display: flex; flex-direction: column; gap: var(--space-3); }
.ico { width: 14px; height: 14px; flex: none; }
.d-head { display: flex; align-items: center; gap: 10px; }
.d-head .status-text { font-weight: var(--font-weight-semibold); }
.d-title { font-size: var(--font-size-lg); line-height: 1.33; flex: 1; min-width: 0; }
.summary { margin: 0; color: var(--text-secondary); }
.sec { font-size: var(--font-size-sm); font-weight: var(--font-weight-semibold); margin: var(--space-2) 0 var(--space-2); }
section { display: flex; flex-direction: column; }
.values { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: var(--space-3); }
.value { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
.value-row { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
.rule { display: flex; gap: var(--space-2); align-items: flex-start; }
.rule .ico { width: 16px; height: 16px; margin-top: 2px; color: var(--icon-default); }
.affected { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.trace-chip { display: inline-flex; align-items: center; gap: 4px; height: 22px; padding: 0 var(--space-2); font-size: var(--font-size-xs); color: var(--text-primary); background: var(--bg-muted); border: 1px solid var(--border-subtle); border-radius: var(--radius-sm); text-decoration: none; }
.trace-chip:hover { border-color: var(--border-default); text-decoration: none; }
.trace-chip .badge { height: 16px; padding: 0 4px; }
.doc { height: auto; padding: 0; align-self: flex-start; }
blockquote { margin: 0; padding-left: 11px; border-left: 3px solid var(--border-default); color: var(--text-secondary); }
.resolved { padding: var(--space-3); border: 1px solid var(--status-success-border); background: var(--status-success-bg); border-radius: var(--radius-md); }
.options { display: flex; gap: 20px; flex-wrap: wrap; margin-bottom: var(--space-3); }
.option { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
.option input { width: 18px; height: 18px; margin: 0; accent-color: var(--action-primary); }
.option.off { color: var(--text-disabled); cursor: not-allowed; }
.d-foot { display: flex; align-items: flex-start; gap: var(--space-2); margin-top: var(--space-3); }
.note { flex: 1; }
.b-link { font: inherit; font-weight: var(--font-weight-semibold); color: var(--text-link); background: none; border: 0; padding: 0; cursor: pointer; align-self: flex-start; }
.b-link:disabled { color: var(--text-disabled); cursor: default; }
.fg-error { color: var(--status-error-fg); }
.fg-warning { color: var(--status-warning-fg); }
.fg-success { color: var(--status-success-fg); }
.fg-neutral { color: var(--status-neutral-fg); }
</style>
