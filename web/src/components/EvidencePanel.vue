<script setup lang="ts">
// Evidence panel (plan 4.1): resolves any marker through GET /api/evidence and shows its evidence, with a back-stack.
import { docPath } from '@/router'
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { ArrowLeft, X, FileText, Network, MessageCircle, Briefcase, ThumbsDown } from 'lucide-vue-next'
import { get, post } from '@/api/client'
import type { EvidenceDoc, EvidenceFlag, EvidenceResolved, EvidenceTarget, Evidence, TraceRow } from '@/api/types'
import { parseMarker } from '@/lib/markers'
import { basename, formatDate, formatValue, fullValue } from '@/lib/format'
import { resolvedStatus } from '@/lib/citedText'
import { useEvidence } from '@/composables/useEvidence'
import { useProjects } from '@/composables/useScope'
import { useUi } from '@/stores/ui'
import StatusBadge from './StatusBadge.vue'
import QualifierList from './QualifierList.vue'
import { t } from '@/strings'

const props = defineProps<{ marker: string }>()
const ev = useEvidence()
const router = useRouter()
const ui = useUi()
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
  if (doc.value) return [doc.value.locator, 'document'].filter(Boolean).join(' · ')
  if (flag.value) return t.checks[flag.value.check] ?? 'Sentence check'
  if (m?.kind === 'step') return `Trace step · ${res.value?.step_kind ?? res.value?.step?.kind ?? ''} · ${m.trace}`
  if (m?.kind === 'change') return `Change between traces · ${m.a} → ${m.b}`
  if (m?.kind === 'fact') return `${isProjectAssumption.value ? 'Project assumption' : m.alt ? 'Rejected alternative' : 'Resolved fact'} · ${m.key}`
  return ''
})

const evidenceList = computed<Evidence[]>(() => res.value?.step?.evidence ?? res.value?.fact?.evidence ?? [])
function docMarker(e: Evidence) { return `[${e.source}${e.locator ? `#${e.locator}` : ''}]` }

function openGraph() {
  if (traceId.value) router.push({ name: 'calc', params: { id: traceId.value }, query: { tab: 'graph', ...(projectQuery()) } })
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
async function flagWrong() {
  if (!flag.value) return
  try {
    await post('/chat/feedback', { message_id: flag.value.owner, kind: 'flag_wrong', flag_id: flag.value.id })
    flagFeedbackSent.value = true
    ui.toast('success', 'Thanks, the flag was reported as wrong')
  } catch (e) { ui.fail(e) }
}
</script>

<template>
  <aside class="ev" aria-label="Evidence" data-testid="evidence-panel" @keydown.esc="ev.close()">
    <header class="head">
      <div class="row nav">
        <button v-if="ev.canGoBack.value" class="btn link icon" :aria-label="t.common.back" data-testid="evidence-back" @click="ev.back()"><ArrowLeft class="ico" /></button>
        <span class="caption">{{ ev.origin.value ? `${t.evidence.from}: ${ev.origin.value}` : t.evidence.title }}</span>
        <span class="spacer" />
        <button class="btn link icon" :aria-label="t.common.close" @click="ev.close()"><X class="ico" /></button>
      </div>
      <h2 data-testid="evidence-title">{{ title }}</h2>
      <div class="caption sub">{{ subtitle }}</div>
    </header>

    <div v-if="q.isLoading.value" class="empty">{{ t.common.loading }}</div>
    <div v-else-if="q.error.value" class="empty err" role="alert">
      <div class="label">No evidence found</div>
      <div class="caption">{{ (q.error.value as Error).message }}</div>
      <div class="caption mono">{{ marker }}</div>
    </div>

    <!-- resolved value: trace step, change, fact, project assumption -->
    <template v-else-if="res">
      <section>
        <div class="section-label">{{ t.evidence.value }}</div>
        <div class="row value-row">
          <span class="value-headline" :title="fullValue(res.value, res.unit)">{{ formatValue(res.value, res.unit) }}</span>
          <StatusBadge v-if="status" :status="status" />
          <StatusBadge v-if="trace.data.value?.scenario === 'what_if'" status="what_if" />
        </div>
        <div v-if="res.mode === 'pct' || res.mode === 'delta'" class="caption">{{ res.mode === 'pct' ? 'Relative change' : 'Absolute change' }} of the same step between two traces</div>
      </section>

      <section v-if="isProjectAssumption" class="pa">
        <div class="row"><Briefcase class="ico" /><span class="label">Project assumption in {{ projectName }}</span></div>
        <div v-if="companyFact.data.value" class="caption">
          Replaces the company-level value <strong>{{ formatValue(companyFact.data.value.value, companyFact.data.value.unit) }}</strong>
          ({{ companyFact.data.value.rule ?? 'source rules' }}).
        </div>
        <RouterLink :to="{ name: 'project', params: { id: projectId! }, query: { project: projectId!, tab: 'assumptions' } }" class="caption">Open the project's assumptions</RouterLink>
      </section>

      <section>
        <div class="section-label">{{ t.evidence.qualifiers }}</div>
        <QualifierList :qualifiers="res.qualifiers" :project-label="projectId ? projectName ?? undefined : undefined" />
      </section>

      <section v-if="res.step?.formula || res.step?.reference">
        <div class="section-label">{{ t.evidence.formula }}</div>
        <div v-if="res.step.formula" class="formula mono">{{ res.step.formula }}</div>
        <div v-if="res.step.reference" class="row ref"><FileText class="ico" />{{ res.step.reference }}</div>
      </section>

      <section v-if="res.fact?.rule">
        <div class="section-label">{{ t.evidence.rule }}</div>
        <div>{{ res.fact.rule }}</div>
      </section>

      <section v-if="(res.notes ?? []).length">
        <div class="section-label">{{ t.evidence.notes }}</div>
        <ul class="notes"><li v-for="n in res.notes" :key="n">{{ n }}</li></ul>
      </section>

      <section v-if="evidenceList.length">
        <div class="section-label">{{ t.evidence.evidence }}</div>
        <button v-for="(e, i) in evidenceList" :key="i" class="card" @click="ev.open(docMarker(e))">
          <div class="row"><FileText class="ico" /><span class="label grow">{{ basename(e.source) }}</span>
            <StatusBadge :status="e.status ?? 'unknown'" /></div>
          <div class="caption">{{ [e.locator, formatDate((e.doc_date ?? e.date) as string | null)].filter(x => x && x !== '—').join(' · ') }}</div>
          <blockquote v-if="e.quote" :class="{ current: e.status === 'current' }">“{{ e.quote }}”</blockquote>
        </button>
      </section>

      <section v-if="(res.step?.alternatives ?? res.fact?.alternatives ?? []).length">
        <div class="section-label">{{ t.evidence.alternatives }}</div>
        <div v-for="(a, i) in res.step?.alternatives ?? res.fact?.alternatives" :key="i" class="card static">
          <div class="row"><span class="label grow" :class="{ struck: a.evidence?.status === 'superseded' }">{{ formatValue(a.value, a.unit) }}</span>
            <StatusBadge v-if="a.evidence?.status" :status="a.evidence.status" /></div>
          <div class="caption">{{ a.reason }}</div>
          <button v-if="a.evidence?.source" class="btn link sm" @click="ev.open(docMarker(a.evidence))">{{ basename(a.evidence.source) }}</button>
        </div>
      </section>

      <section v-if="res.fact?.conflicts?.length">
        <div class="section-label">{{ t.evidence.competing }}</div>
        <div v-for="(c, i) in res.fact.conflicts" :key="i" class="row conflict">
          <StatusBadge status="conflict" /><strong>{{ formatValue(c.value, c.unit) }}</strong>
          <button class="btn link sm" @click="ev.open(`[${c.source}]`)">{{ basename(c.source) }}</button>
        </div>
      </section>

      <section v-if="res.step && (res.step.depends_on.length || res.step.used_by.length)">
        <div class="section-label">{{ t.evidence.dependsOn }} / {{ t.evidence.usedBy }}</div>
        <div class="dep-grid">
          <span class="caption">{{ t.evidence.dependsOn }}</span>
          <div>
            <span v-if="!res.step.depends_on.length" class="muted">— ({{ res.step.kind }})</span>
            <button v-for="d in res.step.depends_on" :key="d.id" class="btn link sm dep" data-testid="depends-on" @click="ev.open(d.marker)">{{ d.label }}</button>
          </div>
          <span class="caption">{{ t.evidence.usedBy }}</span>
          <div>
            <span v-if="!res.step.used_by.length" class="muted">— (headline)</span>
            <button v-for="u in res.step.used_by" :key="u.id" class="btn link sm dep" @click="ev.open(`{{${traceId}::${u.id}}}`)">{{ u.label }}</button>
          </div>
        </div>
      </section>

      <section v-if="!evidenceList.length && res.sources.length">
        <div class="section-label">{{ t.evidence.sources }}</div>
        <button v-for="s in res.sources" :key="s" class="btn link sm dep" @click="ev.open(`[${s}]`)"><FileText class="ico" />{{ basename(s) }}</button>
      </section>
    </template>

    <!-- document location -->
    <template v-else-if="doc">
      <section>
        <div class="row"><StatusBadge :status="doc.status" :title="doc.status_reason ?? undefined" />
          <span class="caption">{{ formatDate(doc.doc_date) }}</span></div>
        <div v-if="doc.status_reason" class="caption">{{ doc.status_reason }}</div>
        <div class="caption mono path">{{ doc.id }}</div>
      </section>
      <section>
        <div class="section-label">{{ t.evidence.passage }}{{ doc.locator ? ` · ${doc.locator}` : '' }}</div>
        <blockquote v-if="doc.passage" class="current passage">{{ doc.passage }}</blockquote>
        <div v-else class="muted">{{ t.evidence.noPassage }}</div>
      </section>
    </template>

    <!-- sentence flag -->
    <template v-else-if="flag">
      <section>
        <div class="row"><StatusBadge :status="flag.override ? 'overridden' : 'flagged'" /><span class="label">{{ flag.check }}</span></div>
        <p class="msg">{{ flag.message }}</p>
      </section>
      <section v-if="flag.facts.length">
        <div class="section-label">Values involved</div>
        <button v-for="f in flag.facts" :key="f" class="btn link sm dep" @click="ev.open(f)">{{ f }}</button>
      </section>
      <section v-if="flag.override">
        <div class="section-label">{{ t.evidence.override }}</div>
        <div>{{ flag.override.reason }}</div>
        <div class="caption">{{ flag.override.user }} · {{ formatDate(flag.override.at, true) }}</div>
      </section>
      <section>
        <button class="btn sm" :disabled="flagFeedbackSent" data-testid="flag-wrong" @click="flagWrong"><ThumbsDown class="ico" />Flag is wrong</button>
      </section>
    </template>

    <footer v-if="data && !flag" class="foot">
      <button v-if="traceId" class="btn" @click="openGraph"><Network class="ico" />{{ t.evidence.openGraph }}</button>
      <RouterLink v-if="doc" class="btn" :to="{ path: docPath(doc.id), query: { ...projectQuery(), ...(doc.locator ? { loc: doc.locator } : {}) } }">
        <FileText class="ico" />{{ t.evidence.openDocument }}</RouterLink>
      <button class="btn link" @click="askInChat"><MessageCircle class="ico" />{{ t.evidence.askInChat }}</button>
    </footer>
  </aside>
</template>

<style scoped>
.ev { display: flex; flex-direction: column; background: var(--bg-surface); border-left: 1px solid var(--border-subtle); overflow-y: auto; min-height: 0; }
.head { padding: var(--space-4) var(--space-4) var(--space-3); border-bottom: 1px solid var(--border-subtle); }
.nav { margin-bottom: var(--space-2); }
.sub { margin-top: var(--space-1); word-break: break-all; }
section { padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--border-subtle); display: flex; flex-direction: column; gap: var(--space-2); }
.value-row { gap: var(--space-3); }
.ico { width: 16px; height: 16px; flex: none; }
.formula { background: var(--bg-muted); padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); }
.ref { color: var(--text-link); gap: var(--space-2); }
.card {
  display: flex; flex-direction: column; gap: 4px; text-align: left; font: inherit; color: inherit; width: 100%;
  padding: var(--space-3); background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); cursor: pointer;
}
.card:hover { border-color: var(--border-default); background: var(--bg-muted); }
.card.static { cursor: default; }
.card.static:hover { background: var(--bg-surface); }
.grow { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
blockquote { margin: 0; padding-left: var(--space-3); border-left: 2px solid var(--border-default); color: var(--text-secondary); }
blockquote.current { border-left: 3px solid var(--action-primary); color: var(--text-primary); }
.passage { white-space: pre-wrap; font-size: var(--font-size-sm); max-height: 360px; overflow: auto; }
.struck { text-decoration: line-through; color: var(--text-tertiary); }
.dep-grid { display: grid; grid-template-columns: 88px 1fr; gap: var(--space-2) var(--space-3); align-items: start; }
.dep { height: auto; padding: 2px 0; text-align: left; white-space: normal; display: flex; }
.pa { background: var(--status-info-bg); color: var(--status-info-fg); }
.notes { margin: 0; padding-left: var(--space-4); }
.path { word-break: break-all; }
.msg { font-size: var(--font-size-md); margin: 0; }
.conflict { gap: var(--space-2); }
.err { color: var(--status-error-fg); }
.foot { position: sticky; bottom: 0; margin-top: auto; display: flex; gap: var(--space-2); padding: var(--space-3) var(--space-4); background: var(--bg-surface); border-top: 1px solid var(--border-subtle); }
</style>
