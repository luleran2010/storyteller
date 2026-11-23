<script setup lang="ts">
// Data issues review queue (plan 3.3, S8a): title row with the inline description and "Audit log", tabs Open ·
// Resolved · All, ST / FilterBar, then the issue list (470 px, grouped by entity, sorted by impact on headline
// figures) beside the issue detail (?issue=). In a project: the issues its documents induce (a conflict between two of
// its documents, or an issue found in one of them).
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { Search, Layers, ArrowLeftRight, AlertCircle, CalendarX, Clock, Ban, Info } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { Issue } from '@/api/types'
import { useScope } from '@/composables/useScope'
import { useEvidence } from '@/composables/useEvidence'
import { useCrumbs } from '@/composables/useCrumbs'
import { useUrlFilters } from '@/composables/useUrlFilters'
import { basename, formatDate, formatValue, humanize } from '@/lib/format'
import IssueDetail from '@/components/IssueDetail.vue'
import QueryState from '@/components/QueryState.vue'
import Banner from '@/components/Banner.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.issues }])
const route = useRoute()
const router = useRouter()
const { projectId, project } = useScope()
const ev = useEvidence()
const filters = useUrlFilters()
const type = filters.text('type')
const status = filters.text<'open' | 'resolved' | 'all'>('status', 'open', ['open', 'resolved', 'all'])
const entity = filters.text('entity')
const search = filters.text('q')
const headlineOnly = filters.flag('headline')

type Row = Issue & { impact: number; dependent_traces: number }
const base = computed(() => ({ type: type.value, entity: entity.value, project: projectId.value ?? '' }))
const openQ = useQuery({ queryKey: computed(() => ['issues', { ...base.value, status: 'open' }]), queryFn: () => get<Row[]>('/issues', { ...base.value, status: 'open' }) })
const resolvedQ = useQuery({ queryKey: computed(() => ['issues', { ...base.value, status: 'resolved' }]), queryFn: () => get<Row[]>('/issues', { ...base.value, status: 'resolved' }) })
const all = computed(() => status.value === 'open' ? openQ.data.value ?? [] : status.value === 'resolved' ? resolvedQ.data.value ?? []
  : [...(openQ.data.value ?? []), ...(resolvedQ.data.value ?? [])])
const loading = computed(() => (status.value !== 'resolved' && openQ.isLoading.value) || (status.value !== 'open' && resolvedQ.isLoading.value))
const rows = computed(() => all.value.filter(i => {
  if (headlineOnly.value && !i.impact) return false
  const s = search.value.trim().toLowerCase()
  return !s || `${i.summary} ${i.entity_id ?? ''} ${i.fact_key ?? ''}`.toLowerCase().includes(s)
}))
const counts = computed(() => ({ open: openQ.data.value?.length ?? 0, resolved: resolvedQ.data.value?.length ?? 0 }))

const selected = computed(() => (typeof route.query.issue === 'string' ? route.query.issue : null))
function select(id: string) { router.replace({ query: { ...route.query, issue: id } }) }
// the first issue opens beside the list when none is chosen (S8a shows the queue with one issue open)
watch(rows, r => { if (!selected.value && r.length) select(r[0].id) })

const entities = computed(() => [...new Set(all.value.map(i => i.entity_id).filter(Boolean) as string[])].sort())
const groups = computed(() => {
  const by = new Map<string, Row[]>()
  for (const i of rows.value) {
    const k = i.entity_id ?? '(no entity)'
    by.set(k, [...(by.get(k) ?? []), i])
  }
  const sev = (s: string) => (s === 'high' ? 0 : s === 'medium' ? 1 : 2)
  return [...by.entries()]
    .map(([k, items]) => ({ entity: k, items: items.sort((a, b) => b.impact - a.impact || sev(a.severity) - sev(b.severity)),
      impact: items.reduce((n, i) => n + i.impact, 0), traces: items.reduce((n, i) => n + i.dependent_traces, 0) }))
    .sort((a, b) => b.impact - a.impact || b.items.length - a.items.length)
})

const TYPE: Record<string, { label: string; icon: unknown; tone: string }> = {
  conflict: { label: 'Conflict', icon: ArrowLeftRight, tone: 'error' },
  plausibility: { label: 'Plausibility', icon: AlertCircle, tone: 'warning' },
  coverage: { label: 'Coverage gap', icon: CalendarX, tone: 'warning' },
  expired_source: { label: 'Expired source', icon: Clock, tone: 'warning' },
  unsupported_claim: { label: 'Unapproved claim', icon: Ban, tone: 'error' },
  missing_context: { label: 'Missing context', icon: Info, tone: 'neutral' },
}
const typeOf = (i: Row) => TYPE[i.type] ?? { label: humanize(i.type), icon: Info, tone: 'neutral' }
function details(i: Row): Record<string, unknown> { try { return JSON.parse(i.details_json) } catch { return {} } }
interface Val { value: string; unit?: string | null; doc?: string }
function values(i: Row): { winner?: Val; others: Val[] } {
  const d = details(i) as { winner?: Val; competing?: Val[]; value?: string; unit?: string }
  if (i.type === 'conflict') return { winner: d.winner, others: d.competing ?? [] }
  if (i.type === 'plausibility' && d.value) return { others: [{ value: d.value, unit: d.unit }] }
  return { others: [] }
}
function factMarker(i: Row) { return i.fact_key ? `{{fact:${i.fact_key}}}` : null }
function line3(i: Row): string {
  const d = details(i) as { winner?: Val; diagnosis?: string; missing?: string[]; quote?: string; present?: number; expected?: number }
  if (i.type === 'conflict') return [d.winner?.doc ? `rule winner: ${basename(d.winner.doc)}` : null, `open since ${formatDate(i.created_at)}`].filter(Boolean).join('  ·  ')
  if (i.type === 'plausibility') return d.diagnosis ? `diagnosis: ${d.diagnosis}` : ''
  if (i.type === 'coverage') return `${d.present ?? '?'} of ${d.expected ?? '?'} periods present${d.missing?.length ? `; missing ${d.missing.join(', ')}` : ''}`
  if (d.quote) return `“${d.quote}”`
  return ''
}
</script>

<template>
  <div class="page issues-page">
    <div class="title-row">
      <h1>{{ t.nav.issues }}</h1>
      <span class="count">review queue  ·  grouped by entity  ·  sorted by impact on headline figures</span>
      <div class="actions"><RouterLink class="btn ghost" :to="{ name: 'audit' }">Audit log</RouterLink></div>
    </div>
    <Banner v-if="projectId" type="project-scope" data-testid="issues-scope">
      Project scope: {{ project?.name ?? projectId }} · issues its documents induce: conflicts between two of its documents, and issues found in one of them.
    </Banner>
    <div class="tabs" role="tablist" aria-label="Issue status">
      <button role="tab" :aria-selected="status === 'open'" data-testid="tab-open" @click="status = 'open'">Open · {{ counts.open }}</button>
      <button role="tab" :aria-selected="status === 'resolved'" data-testid="tab-resolved" @click="status = 'resolved'">Resolved · {{ counts.resolved }}</button>
      <button role="tab" :aria-selected="status === 'all'" data-testid="tab-all" @click="status = 'all'">All · {{ counts.open + counts.resolved }}</button>
    </div>
    <div class="filterbar">
      <label class="fb-search"><Search aria-hidden="true" /><input v-model="search" type="search" placeholder="Search entity, attribute or document" aria-label="Search issues"></label>
      <select v-model="type" class="fb-select" :class="{ set: type }" aria-label="Type"><option value="">Type</option>
        <option v-for="x in ['conflict', 'plausibility', 'coverage', 'missing_context', 'unsupported_claim']" :key="x" :value="x">{{ TYPE[x]?.label ?? humanize(x) }}</option></select>
      <select v-model="status" class="fb-select set" aria-label="Status" data-testid="issue-status">
        <option value="open">Status: open</option><option value="resolved">Status: resolved</option><option value="all">Status: all</option></select>
      <select v-model="entity" class="fb-select" :class="{ set: entity }" aria-label="Entity"><option value="">Entity</option>
        <option v-for="e in entities" :key="e" :value="e">{{ e }}</option></select>
      <span class="spacer" />
      <label class="fb-toggle"><input v-model="headlineOnly" type="checkbox">Only issues that affect headline figures</label>
    </div>

    <div class="issue-body">
      <div class="issue-list" aria-label="Issues">
        <QueryState :loading="loading" :error="openQ.error.value ?? resolvedQ.error.value" :empty="!rows.length"
          :empty-text="status === 'open' && !type && !entity && !search.trim() && !headlineOnly ? 'No open issues. The data is consistent.' : 'No issues match.'"
          :empty-hint="status === 'open' && !type && !entity && !search.trim() && !headlineOnly
            ? 'New issues appear here when documents disagree, a value looks implausible or a claim is used without approval.'
            : 'Clear a filter, or look at the resolved issues.'"
          @retry="openQ.refetch(); resolvedQ.refetch()">
          <template v-for="g in groups" :key="g.entity">
            <div class="group-head"><Layers class="ico" aria-hidden="true" /><span class="label">{{ g.entity }}</span><span class="spacer" />
              <span class="caption">{{ g.impact ? `affects ${g.impact} headline trace${g.impact === 1 ? '' : 's'}` : g.traces ? `affects ${g.traces} calculation${g.traces === 1 ? '' : 's'}` : `${g.items.length} issue${g.items.length === 1 ? '' : 's'}` }}</span></div>
            <div v-for="i in g.items" :key="i.id" class="item" :class="{ active: i.id === selected }" data-testid="issue-row">
              <button type="button" class="row-btn" :aria-current="i.id === selected ? 'true' : undefined" :aria-label="i.summary" @click="select(i.id)" />
              <span class="line1">
                <span class="status-text" :class="`fg-${typeOf(i).tone}`"><component :is="typeOf(i).icon" aria-hidden="true" />{{ typeOf(i).label }}</span>
                <span v-if="i.status !== 'open'" class="status-text fg-success">· resolved</span>
                <span class="title">{{ i.summary }}</span>
              </span>
              <span v-if="values(i).winner || values(i).others.length" class="vals">
                <button v-if="values(i).winner && factMarker(i)" type="button" class="cite st-current" @click="ev.open(factMarker(i)!, 'data issues')">{{ formatValue(values(i).winner!.value, values(i).winner!.unit ?? null) }}</button>
                <template v-for="(v, k) in values(i).others" :key="k">
                  <span v-if="values(i).winner || k > 0" class="caption">vs</span>
                  <span class="cite st-unverified" title="Not the value in use">{{ formatValue(v.value, v.unit ?? null) }}</span>
                </template>
              </span>
              <span v-if="line3(i)" class="text">{{ line3(i) }}</span>
            </div>
          </template>
        </QueryState>
      </div>
      <aside class="issue-detail" aria-label="Issue detail">
        <IssueDetail v-if="selected" :id="selected" :key="selected" />
        <div v-else class="empty">Choose an issue to see its values, evidence and decision.
          <div class="caption" style="margin-top: 8px">Decide the issues that affect headline figures first; each decision needs a reason and makes dependent calculations stale.</div></div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.issues-page { max-width: none; height: 100%; display: flex; flex-direction: column; }
.ico { width: 16px; height: 16px; flex: none; }
/* list 470 + detail 666 */
.issue-body { flex: 1; min-height: 0; display: grid; grid-template-columns: 470px minmax(0, 1fr); gap: var(--space-4); max-width: 1152px; }
.issue-list { overflow-y: auto; background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
.issue-detail { overflow-y: auto; background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); padding: var(--space-4) 20px; }
/* group header 32 px: stack icon, entity, impact right-aligned */
.group-head { display: flex; align-items: center; gap: var(--space-2); height: 32px; padding: 0 var(--space-4); background: var(--bg-muted); }
.group-head .ico { color: var(--icon-default); }
/* issue row: padding 10 16, three lines; selected bg.selected with a 3 px bar */
.item { position: relative; display: flex; flex-direction: column; gap: 5px; width: 100%; padding: 10px var(--space-4); text-align: left; font: inherit; color: inherit; background: none; border: 0; border-bottom: 1px solid var(--border-subtle); cursor: pointer; }
.item:hover { background: var(--bg-muted); }
.row-btn { position: absolute; inset: 0; width: 100%; padding: 0; border: 0; background: transparent; cursor: pointer; }
.row-btn:focus-visible { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: -2px; }
.vals .cite.st-current { position: relative; z-index: 1; cursor: pointer; }
.item.active { background: var(--bg-selected); }
.item.active::before { content: ''; position: absolute; left: 0; top: 0; bottom: 0; width: 3px; background: var(--action-primary); }
.line1 { display: flex; align-items: center; gap: var(--space-2); min-width: 0; }
.line1 .status-text { flex: none; font-weight: var(--font-weight-semibold); }
.title { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.vals { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.vals .cite { cursor: default; }
.line1, .text { pointer-events: none; }
.text { font-size: var(--font-size-xs); line-height: 1.33; color: var(--text-tertiary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fg-error { color: var(--status-error-fg); }
.fg-warning { color: var(--status-warning-fg); }
.fg-success { color: var(--status-success-fg); }
.fg-neutral { color: var(--status-neutral-fg); }
@media (max-width: 1100px) { .issue-body { grid-template-columns: minmax(0, 1fr); } }
</style>
