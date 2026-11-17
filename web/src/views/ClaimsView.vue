<script setup lang="ts">
// Claim register (plan 3.7, S8b): title row with the inline description, "Audit log" and "Propose claim"; tabs All ·
// Approved · Pending · Rejected; ST / FilterBar; left the claim table (ID · Claim · Status · Used in) with the phrase
// check below it, right the claim detail with the decision. Claim decisions and proposals have no API endpoint yet
// (README, Known gaps), so those controls are shown disabled.
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { Search, CheckCircle2, XCircle, Clock, CircleHelp } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { Claim, Issue } from '@/api/types'
import { useCrumbs } from '@/composables/useCrumbs'
import { useSession } from '@/stores/session'
import { docPath } from '@/router'
import { basename } from '@/lib/format'
import QueryState from '@/components/QueryState.vue'
import ReasonField from '@/components/ReasonField.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.claims }])
const route = useRoute()
const router = useRouter()
const session = useSession()
const search = ref('')
const status = ref('')
const usedFilter = ref('')
const showUse = ref(true)
const claims = useQuery({ queryKey: ['claims'], queryFn: () => get<Claim[]>('/claims') })
// where a claim is used in outgoing material: the claim-usage issues (open and resolved)
const usage = useQuery({
  queryKey: ['issues', { type: 'unsupported_claim', status: 'all' }],
  queryFn: async () => [...await get<Issue[]>('/issues', { type: 'unsupported_claim', status: 'open' }), ...await get<Issue[]>('/issues', { type: 'unsupported_claim', status: 'resolved' })],
})
function usedIn(id: string) {
  return (usage.data.value ?? []).map(i => ({ i, d: JSON.parse(i.details_json ?? '{}') as { claim?: string; doc?: string } })).filter(x => x.d.claim === id)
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
watch(selectedId, () => { decision.value = '' })
</script>

<template>
  <div class="page">
    <div class="title-row">
      <h1>{{ t.nav.claims }}</h1>
      <span class="count">claim register  ·  company level  ·  only approved claims can appear in narratives and chat answers</span>
      <div class="actions">
        <RouterLink class="btn ghost" :to="{ name: 'audit' }">Audit log</RouterLink>
        <button class="btn" disabled title="Not available yet: claims come from the claim register document; the API has no proposal endpoint">Propose claim</button>
      </div>
    </div>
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
                  <td><div>{{ c.text }}</div><div class="caption">{{ c.status }}{{ c.reason ? `: ${c.reason}` : c.basis ? `: ${c.basis}` : '' }}</div></td>
                  <td><span class="status-text" :class="`fg-${st(c.status).tone}`"><component :is="st(c.status).icon" aria-hidden="true" />{{ c.status ?? 'unknown' }}</span></td>
                  <td class="used">
                    <template v-if="showUse">
                      <div v-for="u in usedIn(c.id)" :key="u.i.id">
                        <RouterLink v-if="u.d.doc" :to="{ path: docPath(u.d.doc) }" @click.stop>{{ basename(u.d.doc) }}</RouterLink>
                        <RouterLink :to="{ name: 'issues', query: { issue: u.i.id } }" @click.stop> · issue {{ u.i.status }}</RouterLink>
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
            <button class="link-btn" disabled title="Not available yet: the API has no proposal endpoint">Propose it as a new claim</button>
          </div>
        </section>
      </div>

      <!-- claim detail -->
      <aside v-if="selected" class="card detail" aria-label="Claim detail">
        <div class="d-head"><span class="status-text" :class="`fg-${st(selected.status).tone}`"><component :is="st(selected.status).icon" aria-hidden="true" />{{ selected.status }}</span>
          <span class="mono label">{{ selected.id }}</span></div>
        <div class="d-text">{{ selected.text }}</div>
        <div v-if="selected.reason || selected.basis" class="caption">{{ selected.basis ? `basis: ${selected.basis}` : `reason: ${selected.reason}` }}</div>
        <h3 class="sec">Evidence attached</h3>
        <div class="muted">{{ selected.basis ?? 'No evidence attached in the register.' }}</div>
        <h3 class="sec">Where it is used</h3>
        <div v-if="usedIn(selected.id).length" class="uses">
          <div v-for="u in usedIn(selected.id)" :key="u.i.id">
            <RouterLink v-if="u.d.doc" :to="{ path: docPath(u.d.doc) }">{{ basename(u.d.doc) }}</RouterLink>
            <RouterLink :to="{ name: 'issues', query: { issue: u.i.id } }"> · issue {{ u.i.status }}</RouterLink>
          </div>
        </div>
        <div v-else class="muted">Not used yet. Until approved, narrative plans block it.</div>
        <template v-if="selected.status === 'pending' || session.can('approve')">
          <h3 class="sec">Decision</h3>
          <ReasonField v-model="decision" disabled placeholder="Why is this decision correct? The reason is stored in the audit log." />
          <p class="caption">A reason and at least one evidence item are required. Only the head of sustainability can approve or reject. The decision is written to the audit log.</p>
          <div class="d-foot" title="Not available yet: claims come from the claim register document; the API has no decision endpoint">
            <button class="btn danger" disabled>Reject</button><button class="btn primary" disabled>Approve</button>
          </div>
        </template>
      </aside>
    </div>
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
