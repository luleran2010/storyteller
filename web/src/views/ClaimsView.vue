<script setup lang="ts">
// Claim register (plan 3.7, S8b): title row with the inline description, "Audit log" and "Propose claim"; tabs All ·
// Approved · Pending · Rejected; ST / FilterBar; left the claim table (ID · Claim · Status · Used in) with the phrase
// check below it, right the claim detail with the decision. Besides the register document's claims, the list holds
// claims the app added: detected in narrative drafts (pending, with the narrative and sentence), found in outgoing
// material by Find claims on a document page, or proposed here. "Used in" combines the claim-usage issues (phrase
// matches of unapproved claims) with the sentences a person proposed or confirmed through Find claims.
// Decisions (head of sustainability, reason, audit) are stored in the app over the register document. In a project:
// the claims from its documents (the register, a document Find claims found it in, a document that uses it).
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Search, CheckCircle2, XCircle, Clock, CircleHelp } from 'lucide-vue-next'
import { get, post } from '@/api/client'
import type { Claim, Issue } from '@/api/types'
import { useCrumbs } from '@/composables/useCrumbs'
import { useUrlFilters } from '@/composables/useUrlFilters'
import { useScope } from '@/composables/useScope'
import { useSession } from '@/stores/session'
import { docPath } from '@/router'
import { basename } from '@/lib/format'
import QueryState from '@/components/QueryState.vue'
import Banner from '@/components/Banner.vue'
import ReasonField from '@/components/ReasonField.vue'
import StDialog from '@/components/StDialog.vue'
import Term from '@/components/Term.vue'
import { useUi } from '@/stores/ui'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.claims }])
const route = useRoute()
const router = useRouter()
const session = useSession()
const ui = useUi()
const qc = useQueryClient()
const filters = useUrlFilters()
const search = filters.text('q')
const status = filters.text('status', '', ['', 'approved', 'pending', 'rejected'])
const usedFilter = ref('')
const showUse = ref(true)
const { projectId, project } = useScope()
const claims = useQuery({ queryKey: computed(() => ['claims', projectId.value ?? '']),
  queryFn: () => get<Claim[]>('/claims', projectId.value ? { project: projectId.value } : {}) })
// where a claim is used in outgoing material: the claim-usage issues (open and resolved), plus the sentences a person
// proposed or confirmed with Find claims (the claim's documents)
const usage = useQuery({
  queryKey: ['issues', { type: 'unsupported_claim', status: 'all' }],
  queryFn: async () => [...await get<Issue[]>('/issues', { type: 'unsupported_claim', status: 'open' }), ...await get<Issue[]>('/issues', { type: 'unsupported_claim', status: 'resolved' })],
})
type Use = { key: string; doc?: string; issue?: Issue; quote?: string }
function usedIn(id: string): Use[] {
  const out: Use[] = (usage.data.value ?? []).map(i => ({ i, d: JSON.parse(i.details_json ?? '{}') as { claim?: string; doc?: string } }))
    .filter(x => x.d.claim === id).map(x => ({ key: x.i.id, doc: x.d.doc, issue: x.i }))
  for (const u of (claims.data.value ?? []).find(c => c.id === id)?.documents ?? []) {
    const known = out.find(o => o.doc === u.doc_id)
    if (known) known.quote = u.quote
    else out.push({ key: `doc:${u.doc_id}:${u.quote}`, doc: u.doc_id, quote: u.quote })
  }
  return out
}
function score(text: string, phrase: string) {
  const words = phrase.toLowerCase().split(/\s+/).filter(w => w.length > 2)
  return { words: words.length, hits: words.filter(w => text.toLowerCase().includes(w)).length }
}
const rows = computed(() => (claims.data.value ?? [])
  .filter(c => !status.value || c.status === status.value)
  .filter(c => !usedFilter.value || (usedFilter.value === 'used' ? usedIn(c.id).length > 0 : usedIn(c.id).length === 0))
  .map(c => ({ c, s: score(c.text, search.value) }))
  .filter(x => !x.s.words || x.s.hits > 0)
  .sort((a, b) => b.s.hits - a.s.hits || a.c.id.localeCompare(b.c.id))
  .map(x => x.c))
const count = (s: string) => (claims.data.value ?? []).filter(c => c.status === s).length

const STATUS: Record<string, { icon: unknown; tone: string }> = {
  approved: { icon: CheckCircle2, tone: 'success' }, rejected: { icon: XCircle, tone: 'error' }, pending: { icon: Clock, tone: 'warning' },
}
const st = (s?: string | null) => STATUS[s ?? ''] ?? { icon: CircleHelp, tone: 'neutral' }

// selected claim (?claim=), the first one by default
const selectedId = computed(() => (typeof route.query.claim === 'string' ? route.query.claim : rows.value[0]?.id ?? null))
const selected = computed(() => (claims.data.value ?? []).find(c => c.id === selectedId.value) ?? null)
function select(id: string) { router.replace({ query: { ...route.query, claim: id } }) }

// phrase check: the best matching claim for a phrase (word overlap; the API has no meaning-based matching endpoint)
const phrase = ref('')
const match = computed(() => {
  if (phrase.value.trim().length < 3) return null
  const best = (claims.data.value ?? []).map(c => ({ c, s: score(c.text, phrase.value) })).filter(x => x.s.hits > 0)
    .sort((a, b) => b.s.hits / b.s.words - a.s.hits / a.s.words)[0]
  return best?.c ?? null
})
const approvedMatch = computed(() => match.value?.status === 'approved')
const decision = ref('')
const decisionError = ref('')
const deciding = ref(false)
watch(selectedId, () => { decision.value = ''; decisionError.value = '' })
async function decide(status: 'approved' | 'rejected') {
  if (!selected.value) return
  if (!decision.value.trim()) { decisionError.value = 'A reason is required.'; return }
  deciding.value = true
  try {
    await post(`/claims/${selected.value.id}/decision`, { status, reason: decision.value })
    ui.toast('success', `${selected.value.id} ${status}`)
    decision.value = ''; decisionError.value = ''
    qc.invalidateQueries({ queryKey: ['claims'] })
    qc.invalidateQueries({ queryKey: ['narrative'] })
    qc.invalidateQueries({ queryKey: ['issues'] })      // approving closes the claim's usage issues
  } catch (e) { decisionError.value = (e as Error).message } finally { deciding.value = false }
}
const SOURCE: Record<string, string> = { register: 'register document', narrative: 'detected in a narrative', document: 'found in a document', manual: 'proposed in the app' }

// propose a claim (pending until the head of sustainability decides); the phrase check can pre-fill it
const proposing = ref(false)
const proposal = ref('')
const proposalReason = ref('')
const proposalError = ref('')
function openProposal(text = '') { proposal.value = text; proposalReason.value = ''; proposalError.value = ''; proposing.value = true }
async function propose() {
  if (proposal.value.trim().length < 8) { proposalError.value = 'Write the full statement as it would be used.'; return }
  try {
    const c = await post<Claim>('/claims', { text: proposal.value, reason: proposalReason.value })
    proposing.value = false
    await qc.invalidateQueries({ queryKey: ['claims'] })
    select(c.id)
    ui.toast('success', `${c.id} is ${c.status}`, c.status === 'pending' ? 'The head of sustainability decides on it here.' : undefined)
  } catch (e) { proposalError.value = (e as Error).message }
}
</script>

<template>
  <div class="page">
    <div class="title-row">
      <h1>{{ t.nav.claims }}</h1>
      <span class="count"><Term name="claim">claim</Term> register  ·  only <Term name="approved">approved</Term> claims can appear in narratives and chat answers</span>
      <div class="actions">
        <RouterLink class="btn ghost" :to="{ name: 'audit' }">Audit log</RouterLink>
        <button class="btn" :disabled="!session.can('narrative')" :title="session.can('narrative') ? undefined : session.whyNot('narrative')" data-testid="propose-claim" @click="openProposal()">Propose claim</button>
      </div>
    </div>
    <Banner v-if="projectId" type="project-scope" data-testid="claims-scope">
      Project scope: {{ project?.name ?? projectId }} · claims from its documents: the claim register, documents a claim was found in, and documents that use it.
    </Banner>
    <div class="tabs" role="tablist" aria-label="Claim status">
      <button role="tab" :aria-selected="!status" @click="status = ''">All · {{ claims.data.value?.length ?? 0 }}</button>
      <button role="tab" :aria-selected="status === 'approved'" @click="status = 'approved'">Approved · {{ count('approved') }}</button>
      <button role="tab" :aria-selected="status === 'pending'" @click="status = 'pending'">Pending · {{ count('pending') }}</button>
      <button role="tab" :aria-selected="status === 'rejected'" @click="status = 'rejected'">Rejected · {{ count('rejected') }}</button>
    </div>
    <div class="filterbar">
      <label class="fb-search wide"><Search aria-hidden="true" />
        <input v-model="search" type="search" placeholder="Search claim text, e.g. before using a phrase" aria-label="Search claims" data-testid="claim-search"></label>
      <select v-model="status" class="fb-select" :class="{ set: status }" aria-label="Status"><option value="">Status</option>
        <option value="approved">approved</option><option value="pending">pending</option><option value="rejected">rejected</option></select>
      <select class="fb-select" aria-label="Owner" disabled title="Not available yet: the register has no owners"><option>Owner</option></select>
      <select v-model="usedFilter" class="fb-select" :class="{ set: usedFilter }" aria-label="Used in"><option value="">Used in</option>
        <option value="used">used somewhere</option><option value="unused">not used yet</option></select>
      <span class="spacer" />
      <label class="fb-toggle"><input v-model="showUse" type="checkbox">Show where each claim is used</label>
    </div>

    <div class="claim-body">
      <div class="left">
        <QueryState :loading="claims.isLoading.value" :error="claims.error.value" :empty="!rows.length"
          :empty-text="search ? 'No claim in the register matches this phrase. Do not use it without a claim review.' : undefined" @retry="claims.refetch()">
          <div class="table-wrap">
            <table class="data" data-testid="claim-table">
              <colgroup><col class="c-id"><col><col class="c-st"><col class="c-used"></colgroup>
              <thead><tr><th>ID</th><th>Claim</th><th>Status</th><th>Used in</th></tr></thead>
              <tbody>
                <tr v-for="c in rows" :key="c.id" class="clickable" :class="{ selected: c.id === selectedId }" tabindex="0"
                  @click="select(c.id)" @keydown.enter="select(c.id)">
                  <td class="mono">{{ c.id }}</td>
                  <td><div>{{ c.text }}</div><div class="caption">{{ c.source !== 'register' ? `${SOURCE[c.source ?? '']} · ` : '' }}{{ c.status }}{{ c.reason ? `: ${c.reason}` : c.basis ? `: ${c.basis}` : '' }}</div></td>
                  <td><span class="status-text" :class="`fg-${st(c.status).tone}`"><component :is="st(c.status).icon" aria-hidden="true" />{{ c.status ?? 'unknown' }}</span></td>
                  <td class="used">
                    <template v-if="showUse">
                      <div v-for="u in usedIn(c.id)" :key="u.key" data-testid="claim-use">
                        <RouterLink v-if="u.doc" :to="{ path: docPath(u.doc), query: u.quote ? { quote: u.quote } : {} }" :title="u.quote" @click.stop>{{ basename(u.doc) }}</RouterLink>
                        <RouterLink v-if="u.issue" :to="{ name: 'issues', query: { issue: u.issue.id } }" @click.stop> · issue {{ u.issue.status }}</RouterLink>
                        <span v-else class="secondary"> · confirmed</span>
                      </div>
                      <span v-if="!usedIn(c.id).length" class="secondary">not used yet</span>
                    </template>
                    <span v-else class="secondary">{{ usedIn(c.id).length ? `${usedIn(c.id).length} use${usedIn(c.id).length === 1 ? '' : 's'}` : 'not used yet' }}</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </QueryState>

        <!-- phrase check -->
        <section class="card phrase">
          <div class="phrase-head"><Search class="ico" aria-hidden="true" /><span class="card-title">Check a phrase before using it</span></div>
          <label class="field">
            <span>Phrase</span>
            <input v-model="phrase" class="input" placeholder="e.g. the lowest emissions in its class" data-testid="phrase-check">
            <span class="helper">Matched by words against every claim in the register</span>
          </label>
          <div v-if="match" class="result" data-testid="phrase-result">
            <span class="status-text" :class="`fg-${st(match.status).tone}`"><component :is="st(match.status).icon" aria-hidden="true" />{{ match.status }}</span>
            <div><div>Matches {{ match.id }}  ·  {{ match.text }}</div>
              <div class="caption">{{ match.status === 'approved' ? 'May be used as worded in the register.' : match.status === 'rejected' ? `Do not use. ${match.reason ?? ''}` : `Waiting for a decision. ${match.reason ?? ''}` }}</div></div>
          </div>
          <div v-if="phrase.trim().length >= 3 && !approvedMatch" class="phrase-foot">
            <span class="caption">No approved claim matches this phrase.</span>
            <button class="link-btn" :disabled="!session.can('narrative')" data-testid="propose-phrase" @click="openProposal(phrase)">Propose it as a new claim</button>
          </div>
        </section>
      </div>

      <!-- claim detail -->
      <aside v-if="selected" class="card detail" aria-label="Claim detail">
        <div class="d-head"><span class="status-text" :class="`fg-${st(selected.status).tone}`"><component :is="st(selected.status).icon" aria-hidden="true" />{{ selected.status }}</span>
          <span class="mono label">{{ selected.id }}</span></div>
        <div class="d-text">{{ selected.text }}</div>
        <div v-if="selected.reason || selected.basis" class="caption">{{ selected.basis ? `basis: ${selected.basis}` : `reason: ${selected.reason}` }}</div>
        <div v-if="selected.decided_by" class="caption" data-testid="claim-decided">{{ selected.status }} by {{ selected.decided_by }} on {{ selected.decided_at?.slice(0, 10) }} (in the app, over the register document)</div>
        <h3 class="sec">Source</h3>
        <div v-if="selected.source === 'narrative'" data-testid="claim-source">Detected in
          <RouterLink :to="{ name: 'narrative', params: { id: selected.source_id ?? '' } }">narrative {{ selected.source_id }}</RouterLink>
          <blockquote class="src-quote">{{ selected.sentence }}</blockquote></div>
        <div v-else-if="selected.source === 'document'" data-testid="claim-source">Found in
          <RouterLink :to="{ path: docPath(selected.source_id ?? ''), query: { quote: selected.sentence ?? '' } }">{{ basename(selected.source_id ?? '') }}</RouterLink>,
          proposed by {{ selected.created_by }} on {{ selected.created_at?.slice(0, 10) }}
          <blockquote class="src-quote">{{ selected.sentence }}</blockquote></div>
        <div v-else-if="selected.source === 'manual'" data-testid="claim-source">Proposed by {{ selected.created_by }} on {{ selected.created_at?.slice(0, 10) }}</div>
        <div v-else class="muted" data-testid="claim-source">Claim register document</div>
        <h3 class="sec">Evidence attached</h3>
        <div class="muted">{{ selected.basis ?? 'No evidence attached in the register.' }}</div>
        <h3 class="sec">Where it is used</h3>
        <div v-if="usedIn(selected.id).length" class="uses">
          <div v-for="u in usedIn(selected.id)" :key="u.key" data-testid="claim-detail-use">
            <RouterLink v-if="u.doc" :to="{ path: docPath(u.doc), query: u.quote ? { quote: u.quote } : {} }">{{ basename(u.doc) }}</RouterLink>
            <RouterLink v-if="u.issue" :to="{ name: 'issues', query: { issue: u.issue.id } }"> · issue {{ u.issue.status }}</RouterLink>
            <span v-else class="secondary"> · confirmed with Find claims</span>
            <blockquote v-if="u.quote" class="src-quote">{{ u.quote }}</blockquote>
          </div>
        </div>
        <div v-else class="muted">Not used yet. Until approved, narrative plans block it.</div>
        <template v-if="selected.status === 'pending' || session.can('approve')">
          <h3 class="sec">Decision</h3>
          <ReasonField v-model="decision" :disabled="!session.can('approve')" :error="decisionError" testid="claim-reason"
            placeholder="Why is this decision correct? The reason is stored in the audit log." />
          <p class="caption">A reason is required. Only the head of sustainability can approve or reject. The decision is written to the audit log and overrides the register document's status in the app.</p>
          <div class="d-foot" :title="session.can('approve') ? undefined : 'Only the head of sustainability can approve or reject'">
            <button class="btn danger" :disabled="!session.can('approve') || deciding || selected.status === 'rejected'" data-testid="reject-claim" @click="decide('rejected')">Reject</button>
            <button class="btn primary" :disabled="!session.can('approve') || deciding || selected.status === 'approved'" data-testid="approve-claim" @click="decide('approved')">Approve</button>
          </div>
        </template>
      </aside>
    </div>
    <StDialog v-if="proposing" title="Propose a claim" testid="propose-dialog" @close="proposing = false" @submit="propose">
      <label class="field"><span>Claim (as it would be used)</span>
        <textarea v-model="proposal" class="textarea" rows="2" data-testid="proposal-text" placeholder="e.g. The W-34DF is ready for methanol." /></label>
      <ReasonField v-model="proposalReason" optional :error="proposalError" testid="proposal-reason" placeholder="Where would it be used, and what supports it?" />
      <p class="caption">The claim is pending until the head of sustainability approves it. Until then narratives may not use it.</p>
      <template #footer><button type="button" class="btn" @click="proposing = false">{{ t.common.cancel }}</button>
        <button type="submit" class="btn primary" data-testid="proposal-submit">Propose</button></template>
    </StDialog>
  </div>
</template>

<style scoped>
.ico { width: 16px; height: 16px; flex: none; }
.card { background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
.fb-search.wide { width: 340px; }
/* left 716 + detail 420 */
.claim-body { display: grid; grid-template-columns: minmax(0, 716px) minmax(0, 420px); gap: var(--space-4); align-items: start; }
@media (max-width: 1200px) { .claim-body { grid-template-columns: minmax(0, 1fr); } }
.left { display: flex; flex-direction: column; gap: var(--space-4); min-width: 0; }
table.data { table-layout: fixed; }
.c-id { width: 56px; } .c-st { width: 120px; } .c-used { width: 180px; }
.used { font-size: var(--font-size-xs); }
.src-quote { margin: var(--space-1) 0 0; padding: 4px 8px; border-left: 2px solid var(--border-default); background: var(--bg-muted); font-size: var(--font-size-sm); color: var(--text-secondary); }
.fg-error { color: var(--status-error-fg); }
.fg-warning { color: var(--status-warning-fg); }
.fg-success { color: var(--status-success-fg); }
.fg-neutral { color: var(--status-neutral-fg); }
.phrase { padding: 14px var(--space-4) var(--space-4); display: flex; flex-direction: column; gap: 10px; }
.phrase-head { display: flex; align-items: center; gap: var(--space-2); }
.result { display: flex; gap: 10px; align-items: flex-start; padding: 10px var(--space-3); background: var(--bg-muted); border-radius: var(--radius-sm); }
.result .status-text { flex: none; font-weight: var(--font-weight-semibold); }
.phrase-foot { display: flex; gap: var(--space-3); align-items: center; }
.link-btn { font: inherit; font-size: var(--font-size-xs); color: var(--text-link); background: none; border: 0; padding: 0; cursor: pointer; }
.link-btn:disabled { color: var(--text-disabled); cursor: not-allowed; }
.detail { padding: var(--space-4) 20px; display: flex; flex-direction: column; gap: var(--space-2); }
.d-head { display: flex; align-items: center; gap: var(--space-2); }
.d-head .status-text { font-weight: var(--font-weight-semibold); }
.d-text { font-size: var(--font-size-lg); line-height: 1.33; font-weight: var(--font-weight-semibold); }
.sec { font-size: var(--font-size-sm); margin-top: var(--space-2); }
.uses { display: flex; flex-direction: column; gap: 2px; }
.d-foot { display: flex; justify-content: flex-end; gap: var(--space-2); }
</style>
