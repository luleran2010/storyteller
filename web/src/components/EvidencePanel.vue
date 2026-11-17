<script setup lang="ts">
// Evidence panel (plan 4.1, ST / EvidencePanel): resolves any marker through GET /api/evidence and shows its evidence,
// with a back-stack. Header: back (disabled at the root) · "From: …" or the back-stack trail · close; title and kind.
// Sections per kind (03 Screens S3a–S3d):
//   trace step   Value · Qualifiers · Formula and reference · Evidence · Depends on / used by   [Open graph] [Ask in chat]
//   document     Document · Passage · Facts extracted from this passage                         [Open document] [Ask in chat]
//   flag         Sentence · Check · Facts involved                                              [Flag is wrong] [Ask in chat]
//   project ass. Project value · Replaces company-level value · Source and reason              [Open project assumptions] [Ask in chat]
import { docPath } from '@/router'
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useQueries, useQuery, useQueryClient } from '@tanstack/vue-query'
import { ArrowLeft, X, BookMarked, Flag } from 'lucide-vue-next'
import { get, post } from '@/api/client'
import type {
  ConversationDetail, DocumentDetail, EvidenceDoc, EvidenceFlag, EvidenceResolved, EvidenceTarget, Evidence, Narrative, TraceRow,
  CitationReport,
} from '@/api/types'
import { parseMarker } from '@/lib/markers'
import { basename, formatDate, formatValue, fullValue } from '@/lib/format'
import { resolvedStatus } from '@/lib/citedText'
import { narrativeReport } from '@/lib/narrativeCitations'
import { useEvidence } from '@/composables/useEvidence'
import { useProjects } from '@/composables/useScope'
import { useUi } from '@/stores/ui'
import StatusBadge from './StatusBadge.vue'
import QualifierList from './QualifierList.vue'
import EvidenceItem from './EvidenceItem.vue'
import MarkerChip from './MarkerChip.vue'
import CitedText from './CitedText.vue'
import AuditButton from './AuditButton.vue'
import EntityChip from './EntityChip.vue'
import { t } from '@/strings'

const props = defineProps<{ marker: string }>()
const ev = useEvidence()
const router = useRouter()
const ui = useUi()
const qc = useQueryClient()
const projects = useProjects()

const parsed = computed(() => parseMarker(props.marker))
const q = useQuery({
  queryKey: computed(() => ['evidence', props.marker]),
  queryFn: () => get<EvidenceTarget>('/evidence', { marker: props.marker }),
  retry: false,
})
const data = computed(() => q.data.value)
const doc = computed(() => (data.value?.kind === 'document' ? (data.value as EvidenceDoc) : null))
const flag = computed(() => (data.value?.kind === 'flag' ? (data.value as EvidenceFlag) : null))
const res = computed(() => (data.value && data.value.kind !== 'document' && data.value.kind !== 'flag' ? (data.value as EvidenceResolved) : null))

const traceId = computed(() => {
  const m = parsed.value
  return m?.kind === 'step' ? m.trace : m?.kind === 'change' ? m.b : null
})
const trace = useQuery({
  queryKey: computed(() => ['calc-row', traceId.value]),
  queryFn: () => get<TraceRow>(`/calcs/${traceId.value}`),
  enabled: computed(() => !!traceId.value),
  select: (r: TraceRow) => ({ status: r.status, scenario: r.scenario, project: r.project, module: r.module }),
  staleTime: 60_000,
  retry: false,
})

const projectId = computed(() => {
  const m = parsed.value
  if (m?.kind === 'fact' && m.project) return m.project
  return res.value?.qualifiers?.project ?? trace.data.value?.project ?? null
})
const projectName = computed(() => projects.data.value?.find(p => p.id === projectId.value)?.name ?? projectId.value)
const isProjectAssumption = computed(() => parsed.value?.kind === 'fact' && !!parsed.value.project)

// project assumption: the company-level value it replaces (plan 4.1)
const companyFact = useQuery({
  queryKey: computed(() => ['fact', parsed.value?.kind === 'fact' ? parsed.value.key : '', null]),
  queryFn: () => get<EvidenceResolved['fact']>(`/facts/${(parsed.value as { key: string }).key}`),
  enabled: isProjectAssumption,
  retry: false,
})

const status = computed(() => {
  if (!res.value) return null
  if (trace.data.value?.status === 'stale') return 'stale'
  return resolvedStatus(props.marker, res.value.qualifiers, res.value.status)
})

const title = computed(() => {
  if (doc.value) return doc.value.title ?? basename(doc.value.id)
  if (flag.value) return `${t.evidence.flag} · ${flag.value.check}`
  return res.value?.label ?? props.marker
})
const subtitle = computed(() => {
  const m = parsed.value
  if (doc.value) return ['Document location', doc.value.locator].filter(Boolean).join('  ·  ')
  if (flag.value) return `Consistency check  ·  ${flag.value.override ? 'overridden' : 'open'}`
  if (m?.kind === 'step') return `Trace step · ${res.value?.step_kind ?? res.value?.step?.kind ?? ''}  ·  ${m.trace}`
  if (m?.kind === 'change') return `Change between traces  ·  ${m.a} to ${m.b}`
  if (m?.kind === 'fact') return isProjectAssumption.value ? `Project assumption  ·  ${projectName.value}` : `${m.alt ? 'Rejected alternative' : 'Resolved fact'}  ·  ${m.key}`
  return ''
})

// back-stack trail for the nested header ("Chat answer › Specific fuel consumption › FAT report"); kept here so the
// evidence composable stays as it is: markers visited in this panel, truncated when going back
const trail = ref<{ marker: string; title: string }[]>([])
watch(() => props.marker, (m, prev) => {
  if (!ev.canGoBack.value) { trail.value = []; return }
  const i = trail.value.findIndex(x => x.marker === m)
  if (i >= 0) trail.value = trail.value.slice(0, i)
  else if (prev) trail.value.push({ marker: prev, title: shortTitle(qc.getQueryData<EvidenceTarget>(['evidence', prev]), prev) })
})
function shortTitle(d: EvidenceTarget | undefined, m: string): string {
  if (!d) return m
  if (d.kind === 'document') return (d as EvidenceDoc).title ?? basename((d as EvidenceDoc).id)
  if (d.kind === 'flag') return `Flag ${(d as EvidenceFlag).check}`
  return ((d as EvidenceResolved).label ?? m).split(',')[0]
}
const backLine = computed(() => {
  if (!ev.canGoBack.value) return ev.origin.value ? `${t.evidence.from}: ${ev.origin.value}` : t.evidence.title
  const first = ev.origin.value ? ev.origin.value[0].toUpperCase() + ev.origin.value.slice(1) : null
  return [first, ...trail.value.map(x => x.title), title.value.split(',')[0]].filter(Boolean).join('  ›  ')
})

// evidence: current sources, then rejected alternatives with their reason (S3a: superseded item "Rejected: …")
const evidenceList = computed<Evidence[]>(() => res.value?.step?.evidence ?? res.value?.fact?.evidence ?? [])
const alternatives = computed(() => res.value?.step?.alternatives ?? res.value?.fact?.alternatives ?? [])
const sourceOnly = computed<Evidence[]>(() => (evidenceList.value.length ? [] : (res.value?.sources ?? []).map(s => ({ source: s, status: 'unknown' as const }))))

// document location: type, version and the facts read from the cited passage come from the document detail
const docDetail = useQuery({
  queryKey: computed(() => ['document', doc.value?.id]),
  queryFn: () => get<DocumentDetail>(`/documents/${doc.value!.id}`),
  enabled: computed(() => !!doc.value), staleTime: 60_000, retry: false,
})
const passageFacts = computed(() => {
  const d = docDetail.data.value
  if (!d || !doc.value?.locator) return []
  return d.facts.filter(f => f.locator && (f.locator === doc.value!.locator || doc.value!.locator!.startsWith(f.locator) || f.locator.startsWith(doc.value!.locator!)))
})
const passage = computed(() => {
  const p = doc.value?.passage ?? ''
  const lines = p.split('\n').map(l => l.trim()).filter(Boolean)
  return { heading: lines.length > 1 && lines[0].length < 80 ? lines[0] : null, body: lines.length > 1 && lines[0].length < 80 ? lines.slice(1) : lines }
})

// sentence flag: the sentence comes from the answer or narrative it belongs to (already loaded on that screen)
const flagSentence = computed<{ text: string; citations: CitationReport | null } | null>(() => {
  const f = flag.value
  if (!f) return null
  for (const [, d] of qc.getQueriesData<ConversationDetail | Narrative>({})) {
    if (!d || typeof d !== 'object') continue
    const turn = (d as ConversationDetail).turns?.find(x => x.id === f.owner)
    const text = turn?.done?.text ?? ((d as Narrative).id === f.owner ? (d as Narrative).text : null)
    if (!text) continue
    if (!turn) { const slice = text.slice(f.start, f.end); return { text: slice, citations: narrativeReport(slice, (d as Narrative).citations) } }
    const cites = turn.done?.citations ?? null
    const shift = (n: number | null | undefined) => (n === null || n === undefined ? n : n - f.start)
    const citations = cites ? {
      ...cites,
      citations: cites.citations.filter(c => c.start >= f.start && c.end <= f.end)
        .map(c => ({ ...c, start: c.start - f.start, end: c.end - f.start, written_start: shift(c.written_start) })),
    } as CitationReport : null
    return { text: text.slice(f.start, f.end), citations }
  }
  return null
})
const factQueries = useQueries({
  queries: computed(() => (flag.value?.facts ?? []).map(m => ({
    queryKey: ['evidence', m], queryFn: () => get<EvidenceTarget>('/evidence', { marker: m }), staleTime: 60_000, retry: false,
  }))),
})
const QK = ['period', 'method', 'scope', 'basis']
const flagFacts = computed(() => (flag.value?.facts ?? []).map((m, i) => ({ marker: m, res: factQueries.value[i]?.data as EvidenceResolved | undefined })))
function differs(k: string) {
  if (k === 'period') return false
  const vals = flagFacts.value.map(f => f.res?.qualifiers?.[k]).filter(v => v !== undefined)
  return new Set(vals).size > 1
}

function openGraph() {
  // the graph opens with this step's node selected (?step=)
  const m = parsed.value
  const step = m?.kind === 'step' || m?.kind === 'change' ? m.step : undefined
  if (traceId.value) router.push({ name: 'calc', params: { id: traceId.value }, query: { tab: 'graph', ...(step ? { step } : {}), ...(projectQuery()) } })
}
function openAssumptions() {
  if (projectId.value) router.push({ name: 'project', params: { id: projectId.value }, query: { project: projectId.value, tab: 'assumptions' } })
}
function askInChat() {
  const focus = traceId.value ? `trace:${traceId.value}` : doc.value ? `document:${doc.value.id}` : projectId.value ? `project:${projectId.value}` : undefined
  router.push({ name: 'chat', query: { ...(focus ? { focus } : {}), ...(projectQuery()) } })
}
function projectQuery() {
  const p = router.currentRoute.value.query.project
  return typeof p === 'string' ? { project: p } : {}
}

const flagFeedbackSent = ref(false)
watch(() => props.marker, () => { flagFeedbackSent.value = false })
async function flagWrong(reason: string) {
  if (!flag.value) return
  await post('/chat/feedback', { message_id: flag.value.owner, kind: 'flag_wrong', flag_id: flag.value.id, comment: reason })
  flagFeedbackSent.value = true
  ui.toast('success', 'Thanks, the flag was reported as wrong')
}
</script>

<template>
  <aside class="ev" aria-label="Evidence" data-testid="evidence-panel" @keydown.esc="ev.close()">
    <!-- ST / EvidencePanel / Header -->
    <header class="head">
      <div class="nav">
        <button class="icon-btn" :disabled="!ev.canGoBack.value" :aria-label="t.common.back" data-testid="evidence-back" @click="ev.back()"><ArrowLeft /></button>
        <span class="back-stack" :title="backLine">{{ backLine }}</span>
        <button class="icon-btn" :aria-label="t.common.close" @click="ev.close()"><X /></button>
      </div>
      <h2 class="title" data-testid="evidence-title">{{ title }}</h2>
      <div class="kind">{{ subtitle }}</div>
    </header>

    <div class="body">
      <div v-if="q.isLoading.value" class="empty">{{ t.common.loading }}</div>
      <div v-else-if="q.error.value" class="empty err" role="alert">
        <div class="label">No evidence found</div>
        <div class="caption">{{ (q.error.value as Error).message }}</div>
        <div class="caption mono">{{ marker }}</div>
      </div>

      <!-- resolved value: trace step, change, fact, project assumption -->
      <template v-else-if="res">
        <section>
          <div class="section-label">{{ isProjectAssumption ? 'Project value' : t.evidence.value }}</div>
          <div class="value-row">
            <span class="value-headline" :title="fullValue(res.value, res.unit)">{{ formatValue(res.value, res.unit) }}</span>
            <StatusBadge v-if="status" :status="status" />
            <StatusBadge v-if="trace.data.value?.scenario === 'what_if' && status !== 'what_if'" status="what_if" />
          </div>
          <div v-if="res.mode === 'pct' || res.mode === 'delta'" class="caption">{{ res.mode === 'pct' ? 'Relative change' : 'Absolute change' }} of the same step between two traces</div>
        </section>

        <section v-if="isProjectAssumption">
          <div class="section-label">Replaces company-level value</div>
          <div class="value-row">
            <span v-if="companyFact.data.value" class="cite st-assumption">{{ formatValue(companyFact.data.value.value, companyFact.data.value.unit) }}<span class="cite-label">· assumption</span></span>
            <span v-else class="muted">—</span>
            <StatusBadge status="company" />
          </div>
          <div class="caption">Company-level figures keep the company-level value. Only traces in the {{ projectName }} scope use the project value.</div>
        </section>

        <section>
          <div class="section-label">{{ t.evidence.qualifiers }}</div>
          <QualifierList :qualifiers="res.qualifiers" :project-label="projectId ? projectName ?? undefined : undefined" />
        </section>

        <section v-if="res.step?.formula || res.step?.reference">
          <div class="section-label">{{ t.evidence.formula }}</div>
          <div v-if="res.step.formula" class="formula mono">{{ res.step.formula }}</div>
          <div v-if="res.step.reference" class="ref"><BookMarked class="ico" aria-hidden="true" />{{ res.step.reference }}</div>
        </section>

        <section v-if="(res.notes ?? []).length">
          <div class="section-label">{{ t.evidence.notes }}</div>
          <ul class="notes"><li v-for="n in res.notes" :key="n">{{ n }}</li></ul>
        </section>

        <section v-if="evidenceList.length || alternatives.length || sourceOnly.length || res.fact?.rule">
          <div class="section-label">{{ isProjectAssumption ? 'Source and reason' : t.evidence.evidence }}</div>
          <EvidenceItem v-for="(e, i) in evidenceList" :key="'e' + i" :evidence="e" @open="m => ev.open(m)" />
          <EvidenceItem v-for="(e, i) in sourceOnly" :key="'s' + i" :evidence="e" @open="m => ev.open(m)" />
          <EvidenceItem v-for="(a, i) in alternatives" :key="'a' + i" :evidence="a.evidence" :value="a.value" :unit="a.unit"
            :rejection="a.reason" @open="m => ev.open(m)" />
          <dl v-if="res.fact?.rule" class="kv"><dt>Origin</dt><dd>{{ res.fact.rule }}</dd></dl>
        </section>

        <section v-if="res.fact?.conflicts?.length">
          <div class="section-label">{{ t.evidence.competing }}</div>
          <div v-for="(c, i) in res.fact.conflicts" :key="i" class="dep-row">
            <StatusBadge status="conflict" /><span class="cite st-unverified">{{ formatValue(c.value, c.unit) }}</span>
            <button class="btn link sm" @click="ev.open(`[${c.source}]`)">{{ basename(c.source) }}</button>
          </div>
        </section>

        <section v-if="res.step">
          <div class="section-label">{{ t.evidence.dependsOn }} / {{ t.evidence.usedBy }}</div>
          <div class="deps">
            <div v-if="!res.step.depends_on.length" class="dep-row"><span class="dep-key">{{ t.evidence.dependsOn }}</span><span class="muted">— ({{ res.step.kind }})</span></div>
            <div v-for="(d, i) in res.step.depends_on" :key="d.id" class="dep-row">
              <span class="dep-key">{{ i === 0 ? t.evidence.dependsOn : '' }}</span>
              <button type="button" class="dep" data-testid="depends-on" @click="ev.open(d.marker)">{{ d.label }}</button>
              <MarkerChip :marker="d.marker" />
            </div>
            <div v-if="!res.step.used_by.length" class="dep-row"><span class="dep-key">{{ t.evidence.usedBy }}</span><span class="muted">— (headline)</span></div>
            <div v-for="(u, i) in res.step.used_by" :key="u.id" class="dep-row">
              <span class="dep-key">{{ i === 0 ? t.evidence.usedBy : '' }}</span>
              <button type="button" class="dep" @click="ev.open(`{{${traceId}::${u.id}}}`)">{{ u.label }}</button>
              <MarkerChip :marker="`{{${traceId}::${u.id}}}`" />
            </div>
          </div>
        </section>
      </template>

      <!-- document location (S3b) -->
      <template v-else-if="doc">
        <section>
          <div class="section-label">Document</div>
          <dl class="kv">
            <dt>Status</dt><dd><StatusBadge :status="doc.status" :title="doc.status_reason ?? undefined" /></dd>
            <template v-if="docDetail.data.value">
              <dt>Type</dt><dd>{{ docDetail.data.value.doc_type.replace(/_/g, ' ') }}</dd>
            </template>
            <dt>Date</dt><dd>{{ formatDate(doc.doc_date) }}</dd>
            <template v-if="docDetail.data.value?.version"><dt>Version</dt><dd>{{ docDetail.data.value.version }}</dd></template>
            <template v-if="docDetail.data.value?.main_entity"><dt>Entities</dt><dd><EntityChip :id="docDetail.data.value.main_entity" /></dd></template>
          </dl>
          <div v-if="doc.status_reason && doc.status !== 'current'" class="caption">{{ doc.status_reason }}</div>
        </section>
        <section>
          <div class="section-label">{{ t.evidence.passage }}</div>
          <div v-if="doc.passage" class="excerpt">
            <div v-if="passage.heading" class="ex-head">{{ passage.heading }}</div>
            <div class="highlight"><span v-for="(l, i) in passage.body" :key="i" class="ex-line">{{ l }}</span></div>
          </div>
          <div v-else class="muted">{{ t.evidence.noPassage }}</div>
        </section>
        <section v-if="passageFacts.length">
          <div class="section-label">Facts extracted from this passage</div>
          <div class="deps">
            <div v-for="f in passageFacts" :key="f.key" class="dep-row">
              <span class="dep-key mono">{{ f.key.split('.').pop() }}</span>
              <button type="button" class="cite st-current" @click="ev.open(`{{fact:${f.key}}}`)">{{ formatValue(f.value, f.unit) }}</button>
            </div>
          </div>
        </section>
      </template>

      <!-- sentence flag (S3c) -->
      <template v-else-if="flag">
        <section>
          <div class="section-label">Sentence</div>
          <div class="sentence-box">
            <Flag class="ico flag-ico" aria-hidden="true" />
            <CitedText v-if="flagSentence" class="sentence" :text="flagSentence.text" :citations="flagSentence.citations" from="sentence flag" />
            <span v-else class="muted">The sentence is shown in the answer it belongs to.</span>
          </div>
        </section>
        <section>
          <div class="section-label">{{ t.evidence.check }}</div>
          <dl class="kv">
            <dt>Check</dt><dd>{{ flag.check }} · {{ (t.checks[flag.check] ?? 'sentence check').toLowerCase() }}</dd>
            <dt>Status</dt><dd><Flag class="ico" :class="{ over: !!flag.override }" aria-hidden="true" />{{ flag.override ? `overridden by ${flag.override.user}` : 'open · no override' }}</dd>
          </dl>
          <p class="msg">{{ flag.message }}</p>
          <div v-if="flag.override" class="caption">Reason: “{{ flag.override.reason }}” · {{ formatDate(flag.override.at, true) }}</div>
        </section>
        <section v-if="flagFacts.length">
          <div class="section-label">Facts involved</div>
          <div class="fact-cols">
            <div v-for="f in flagFacts" :key="f.marker" class="fact-col">
              <MarkerChip :marker="f.marker" from="sentence flag" />
              <div v-for="k in QK" :key="k" class="fq" :class="{ differs: differs(k) }">
                <span class="fq-key">{{ t.qualifiers[k] }}</span>
                <span class="fq-val">{{ f.res?.qualifiers?.[k] ?? '—' }}<span v-if="differs(k)" class="sr-only"> (differs)</span></span>
              </div>
            </div>
          </div>
          <div class="caption">Highlighted: qualifiers that differ apart from the compared period.</div>
        </section>
      </template>
    </div>

    <footer v-if="data" class="foot">
      <AuditButton v-if="flag" label="Flag is wrong" title="Why is this flag wrong?" confirm-label="Report flag as wrong"
        :disabled="flagFeedbackSent || !!flag.override" testid="flag-wrong" :action="flagWrong" />
      <button v-else-if="isProjectAssumption" class="btn" @click="openAssumptions">Open project assumptions</button>
      <button v-else-if="traceId" class="btn" @click="openGraph">{{ t.evidence.openGraph }}</button>
      <RouterLink v-if="doc" class="btn primary" :to="{ path: docPath(doc.id), query: { ...projectQuery(), ...(doc.locator ? { loc: doc.locator } : {}) } }">
        {{ t.evidence.openDocument }}</RouterLink>
      <button class="btn ghost" @click="askInChat">{{ t.evidence.askInChat }}</button>
    </footer>
  </aside>
</template>

<style scoped>
.ev { display: flex; flex-direction: column; background: var(--bg-surface); border-left: 1px solid var(--border-subtle); min-height: 0; overflow: hidden; }
/* header: padding 12 16, gap 8; nav row 32 px (back · trail · close), title 18 semibold, kind 12 secondary */
.head { padding: var(--space-3) var(--space-4); display: flex; flex-direction: column; gap: var(--space-2); border-bottom: 1px solid var(--border-subtle); flex: none; }
.nav { display: flex; align-items: center; gap: var(--space-1); }
.back-stack { flex: 1; min-width: 0; font-size: var(--font-size-xs); line-height: 1.33; color: var(--text-tertiary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.title { font-size: var(--font-size-lg); line-height: 1.33; }
.kind { font-size: var(--font-size-xs); line-height: 1.33; color: var(--text-secondary); word-break: break-word; }
.body { flex: 1; overflow-y: auto; min-height: 0; }
/* ST / EvidencePanel / Section: padding 12 16, gap 8, caption 12 semibold uppercase tertiary */
section { padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--border-subtle); display: flex; flex-direction: column; gap: var(--space-2); }
.value-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.ico { width: 16px; height: 16px; flex: none; }
.formula { background: var(--bg-muted); padding: var(--space-2) 10px; border-radius: var(--radius-sm); font-size: var(--font-size-xs); }
.ref { display: flex; align-items: center; gap: 6px; color: var(--text-link); }
.ref .ico { width: 14px; height: 14px; }
.notes { margin: 0; padding-left: var(--space-4); }
.deps { display: flex; flex-direction: column; gap: 6px; }
.dep-row { display: flex; align-items: center; gap: var(--space-2); min-height: 20px; }
.dep-key { width: 96px; flex: none; font-size: var(--font-size-xs); color: var(--text-tertiary); }
.dep { font: inherit; color: var(--text-primary); background: none; border: 0; padding: 0; text-align: left; cursor: pointer; }
.dep:hover { color: var(--text-link); text-decoration: underline; }
/* passage: excerpt box with heading, context lines and the cited sentence behind a 3 px bar */
.excerpt { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); background: var(--bg-muted); border-radius: var(--radius-md); max-height: 360px; overflow: auto; }
.ex-head { font-weight: var(--font-weight-semibold); }
.highlight { display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-1) var(--space-2); border-left: 3px solid var(--action-primary); background: var(--bg-surface); border-radius: 0 var(--radius-sm) var(--radius-sm) 0; }
.ex-line { white-space: pre-wrap; }
/* sentence flag */
.sentence-box { display: flex; gap: var(--space-2); align-items: flex-start; padding: 10px var(--space-3); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
.flag-ico { color: var(--status-warning-fg); margin-top: 2px; }
.sentence { flex: 1; font-size: var(--font-size-sm); line-height: 1.85; }
.over { color: var(--border-strong); }
.kv dd .ico { color: var(--status-warning-fg); width: 14px; height: 14px; }
.msg { margin: 0; color: var(--text-secondary); }
.fact-cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: var(--space-2); }
.fact-col { display: flex; flex-direction: column; gap: 6px; align-items: flex-start; padding: 10px; border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
.fq { display: flex; flex-direction: column; width: 100%; padding: 2px 4px; border-radius: var(--radius-sm); }
.fq.differs { background: var(--status-warning-bg); }
.fq-key { font-size: var(--font-size-xs); color: var(--text-tertiary); }
.fq-val { color: var(--text-primary); }
.fq.differs .fq-val { color: var(--status-warning-fg); font-weight: var(--font-weight-semibold); }
.err { color: var(--status-error-fg); }
/* footer: 56 px, padding 12 16, gap 8 */
.foot { flex: none; display: flex; gap: var(--space-2); padding: var(--space-3) var(--space-4); background: var(--bg-surface); border-top: 1px solid var(--border-subtle); }
</style>
