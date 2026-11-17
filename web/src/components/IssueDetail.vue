<script setup lang="ts">
// Issue detail (plan 3.3): competing values side by side with their evidence, the applied rule, affected
// calculations, and the actions for the issue type. Every action carries a reason and an audit entry (rule 3);
// an override marks dependent traces stale and offers "recompute now".
import { computed, ref } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { RefreshCw, MessageCircle, FileText } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import { get, post } from '@/api/client'
import type { EvidenceFact, Issue, TraceRow } from '@/api/types'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { useEvidence } from '@/composables/useEvidence'
import { basename, formatDate, formatValue, humanize } from '@/lib/format'
import { docPath } from '@/router'
import AuditButton from './AuditButton.vue'
import StatusBadge from './StatusBadge.vue'
import ValueCell from './ValueCell.vue'
import EntityChip from './EntityChip.vue'
import ProjectChip from './ProjectChip.vue'
import QueryState from './QueryState.vue'
import { t } from '@/strings'

const props = defineProps<{ id: string }>()
const session = useSession()
const ui = useUi()
const qc = useQueryClient()
const ev = useEvidence()
const router = useRouter()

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
function askInChat() { router.push({ name: 'chat', query: { focus: issue.value?.entity_id ? `entity:${issue.value.entity_id}` : undefined } }) }
</script>

<template>
  <QueryState :loading="q.isLoading.value" :error="q.error.value" @retry="q.refetch()">
    <div v-if="issue" class="detail stack" data-testid="issue-detail">
      <div class="row">
        <StatusBadge :status="issue.type === 'conflict' ? 'conflict' : issue.status === 'open' ? 'open' : 'resolved'" :label="humanize(issue.type)" />
        <StatusBadge :status="issue.severity === 'high' ? 'mismatch' : 'pending'" :label="issue.severity" />
        <StatusBadge v-if="issue.status !== 'open'" status="resolved" />
        <EntityChip v-if="issue.entity_id" :id="issue.entity_id" />
        <ProjectChip v-if="issue.project_id" :id="issue.project_id" />
        <span class="spacer" />
        <button class="btn sm" @click="askInChat"><MessageCircle class="ico" />Ask in chat</button>
      </div>
      <h2 class="summary">{{ issue.summary }}</h2>
      <div v-if="issue.fact_key" class="caption mono">{{ issue.fact_key }}</div>

      <div v-if="issue.status !== 'open'" class="panel panel-pad resolved">
        <div class="label">Resolved by {{ issue.resolved_by }} · {{ formatDate(issue.resolved_at, true) }}</div>
        <div>{{ issue.resolution }}</div>
      </div>

      <!-- competing values side by side -->
      <section v-if="candidates.length">
        <div class="section-label">Values</div>
        <div class="values">
          <div v-for="(c, i) in candidates" :key="i" class="value panel" :class="c.role" data-testid="candidate">
            <div class="row">
              <span class="value-headline">{{ formatValue(c.value, c.unit) }}</span>
              <StatusBadge v-if="c.role === 'winner'" status="current" label="used (rule winner)" />
              <StatusBadge v-else-if="c.role === 'implausible'" status="mismatch" label="implausible" />
              <StatusBadge v-else status="conflict" label="competing" />
            </div>
            <button class="btn link sm doc" @click="ev.open(`[${c.doc}]`, 'data issue')"><FileText class="ico" />{{ basename(c.doc) }}</button>
            <StatusBadge v-if="c.status" :status="c.status" />
            <blockquote v-if="c.quote">“{{ c.quote }}”</blockquote>
            <div v-if="c.reason" class="caption">{{ c.reason }}</div>
            <div v-if="c.role !== 'winner' && issue.type === 'conflict'" class="act">
              <AuditButton label="Use this value" size="sm" :disabled="!canAct" :disabled-reason="noPerm"
                title="Use this value instead of the rule winner"
                :description="`Creates a manual override of ${issue.fact_key} = ${formatValue(c.value, c.unit)}. Dependent calculations become stale.`"
                :action="r => override(c.value, c.unit, r, `Chose ${basename(c.doc)}`)" />
            </div>
          </div>
        </div>
        <div v-if="fact.data.value?.rule" class="caption rule">Applied rule: <strong>{{ fact.data.value.rule }}</strong></div>
      </section>

      <!-- other issue types: their facts -->
      <section v-if="issue.type === 'coverage'" class="panel panel-pad">
        <div class="label">{{ details.present }} of {{ details.expected }} expected periods present</div>
        <div class="caption">Missing: {{ (details.missing as string[] ?? []).join(', ') }}</div>
        <button v-if="details.doc" class="btn link sm doc" @click="ev.open(`[${details.doc}]`, 'data issue')"><FileText class="ico" />{{ basename(String(details.doc)) }}</button>
      </section>
      <section v-if="issue.type === 'missing_context' || issue.type === 'unsupported_claim'" class="panel panel-pad">
        <blockquote v-if="details.quote">“{{ details.quote }}”</blockquote>
        <div v-if="details.missing_columns" class="caption">Missing columns: {{ (details.missing_columns as string[]).join(', ') }}</div>
        <RouterLink v-if="details.doc" :to="{ path: docPath(String(details.doc)) }" class="caption">Open {{ basename(String(details.doc)) }}</RouterLink>
        <RouterLink v-if="details.claim" :to="{ name: 'claims' }" class="caption"> · claim {{ details.claim }} in the register</RouterLink>
      </section>

      <!-- actions -->
      <section class="row actions">
        <template v-if="issue.type === 'conflict'">
          <AuditButton label="Accept rule winner" variant="primary" :disabled="!canAct" :disabled-reason="noPerm"
            title="Accept the rule winner" :action="r => resolve(`Accepted rule winner${candidates[0] ? ` ${formatValue(candidates[0].value, candidates[0].unit)}` : ''}. ${r}`)" />
        </template>
        <template v-else-if="issue.type === 'plausibility'">
          <AuditButton v-if="converted" label="Accept diagnosis (convert)" variant="primary" :disabled="!canAct" :disabled-reason="noPerm"
            title="Accept the diagnosis" :description="`Uses the converted value ${converted} ${details.unit ?? ''} as a manual override.`"
            :action="r => override(converted!.replace(/,/g, ''), String(details.unit ?? ''), r, 'Accepted unit diagnosis')" />
          <AuditButton label="Reject value" :disabled="!canAct" :disabled-reason="noPerm" title="Reject the implausible value"
            :action="r => resolve(`Rejected implausible value. ${r}`)" />
        </template>
        <template v-else-if="issue.type === 'coverage'">
          <AuditButton label="Acknowledge with explanation" variant="primary" :disabled="!canAct" :disabled-reason="noPerm"
            title="Acknowledge the coverage gap" :action="r => resolve(`Acknowledged: ${r}`)" />
        </template>
        <template v-else-if="issue.type === 'unsupported_claim'">
          <AuditButton label="Mark as handled" variant="primary" :disabled="!canAct" :disabled-reason="noPerm"
            title="Mark the claim use as handled" description="Record how the use of this claim was handled, e.g. removed from the document or sent for claim review."
            :action="r => resolve(r)" />
        </template>
        <template v-else>
          <AuditButton label="Resolve" variant="primary" :disabled="!canAct" :disabled-reason="noPerm" :action="r => resolve(r)" />
        </template>
        <button class="btn" disabled title="Not available yet: the API has no way to keep an issue open with a status such as 'needs supplier contact'">Needs supplier contact</button>
      </section>

      <div v-if="stale.length" class="banner tone-warning row" role="status" data-testid="stale-banner">
        <span>{{ stale.length }} dependent calculation(s) are now stale.</span>
        <button class="btn sm" :disabled="recomputing || !session.can('calc')" data-testid="recompute" @click="recompute"><RefreshCw class="ico" />Recompute now</button>
      </div>

      <section v-if="issue.affected_traces.length">
        <div class="section-label">Affected calculations ({{ issue.affected_traces.length }})</div>
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>Calculation</th><th class="num">Headline</th><th>Scenario</th><th>Status</th></tr></thead>
            <tbody>
              <tr v-for="tr in issue.affected_traces" :key="tr.trace_id">
                <td><RouterLink :to="{ name: 'calc', params: { id: tr.trace_id } }">{{ tr.module }}</RouterLink>
                  <div class="caption">{{ Object.values(tr.params).map(v => Array.isArray(v) ? v.join('+') : v).join(', ') }}</div></td>
                <td class="num"><template v-for="h in Object.values(tr.headline).slice(0, 1)" :key="h.id">
                  <ValueCell :value="h.value" :unit="h.unit" :marker="`{{${tr.trace_id}::${h.id}}}`" from="data issue" /></template></td>
                <td><StatusBadge :status="tr.scenario === 'what_if' ? 'what_if' : 'reported'" /></td>
                <td><StatusBadge :status="tr.status" /></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  </QueryState>
</template>

<style scoped>
.detail { gap: var(--space-4); }
.ico { width: 14px; height: 14px; flex: none; }
.summary { font-size: var(--font-size-md); line-height: 1.5; }
.values { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: var(--space-3); margin-top: var(--space-2); }
.value { padding: var(--space-3); display: flex; flex-direction: column; gap: var(--space-2); align-items: flex-start; }
.value.winner { border-color: var(--status-success-border); }
.value.implausible { border-color: var(--status-error-border); }
.doc { height: auto; padding: 0; }
blockquote { margin: 0; padding-left: var(--space-3); border-left: 2px solid var(--border-default); color: var(--text-secondary); font-size: var(--font-size-xs); }
.rule { margin-top: var(--space-2); }
.actions { gap: var(--space-2); }
.banner { padding: var(--space-2) var(--space-3); border: 1px solid; border-radius: var(--radius-md); gap: var(--space-3); }
.resolved { border-color: var(--status-success-border); }
.act { margin-top: auto; }
</style>
