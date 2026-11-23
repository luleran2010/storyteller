<script setup lang="ts">
// Suggested claims (document page, outgoing material only: the profile's claim.*.usage_doc_types): the model names the
// sentences where the company makes an environmental or performance claim, and matches registered claims. Same
// pattern as Suggested facts: nothing enters the claim register until a person decides. Propose (a new pending claim,
// with this document and sentence as its source), Confirm use (the sentence uses the matched registered claim) or
// Reject (not a claim). Every decision is an AuditButton (reason, audit entry; optional for Reject).
import { computed, ref } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Megaphone, Quote, ArrowDownToLine, CheckCircle2, XCircle, Clock, CircleHelp } from 'lucide-vue-next'
import { get, post } from '@/api/client'
import type { ClaimSuggestion } from '@/api/types'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import AuditButton from './AuditButton.vue'
import { t } from '@/strings'

const props = defineProps<{ docId: string }>()
const emit = defineEmits<{ locate: [ClaimSuggestion] }>()
const session = useSession()
const ui = useUi()
const qc = useQueryClient()

const key = computed(() => ['claim-suggestions', props.docId])
const q = useQuery({ queryKey: key, queryFn: () => get<ClaimSuggestion[]>('/claim-suggestions', { doc: props.docId }) })
const open = computed(() => (q.data.value ?? []).filter(s => s.status === 'open'))
const decided = computed(() => (q.data.value ?? []).filter(s => s.status !== 'open'))
const showDecided = ref(false)
const STATUS: Record<string, string> = { proposed: 'proposed to the register', linked: 'confirmed as a use of', rejected: 'rejected' }
const summary = computed(() => {
  const n = (s: string) => decided.value.filter(x => x.status === s).length
  return [['proposed', n('proposed')], ['confirmed', n('linked')], ['rejected', n('rejected')]]
    .filter(([, c]) => c).map(([l, c]) => `${c} ${l}`).join(' · ')
})
const ICON: Record<string, { icon: unknown; tone: string }> = {
  approved: { icon: CheckCircle2, tone: 'success' }, rejected: { icon: XCircle, tone: 'error' }, pending: { icon: Clock, tone: 'warning' },
}
const st = (s?: string | null) => ICON[s ?? ''] ?? { icon: CircleHelp, tone: 'neutral' }

const finding = ref(false)
const searched = ref(false)
async function find() {
  finding.value = true
  try {
    const out = await post<ClaimSuggestion[]>('/claim-suggestions', { doc_id: props.docId })
    qc.setQueryData(key.value, out)
    searched.value = true
    const n = out.filter(s => s.status === 'open').length
    ui.toast(n ? 'success' : 'info', n ? `${n} claim${n === 1 ? '' : 's'} found` : 'No new claims found',
      n ? 'Check each sentence in the document before you decide.' : undefined)
  } catch (e) { ui.toast('error', 'Could not find claims', (e as Error).message) } finally { finding.value = false }
}

async function decide(s: ClaimSuggestion, decision: 'propose' | 'link' | 'reject', reason: string) {
  const r = await post<ClaimSuggestion>(`/claim-suggestions/${s.id}/${decision}`, { reason })
  qc.invalidateQueries({ queryKey: key.value })
  qc.invalidateQueries({ queryKey: ['claims'] })
  qc.invalidateQueries({ queryKey: ['issues'] })
  if (r.status === 'proposed') ui.toast('success', `${r.claim_id} is pending in the claim register`, 'The head of sustainability approves or rejects it on the Claims page. Until then a data issue lists this document as using an unapproved claim.')
  else if (r.status === 'linked') ui.toast('success', `Use of ${r.claim_id} recorded`, r.claim_status !== 'approved' ? `${r.claim_id} is ${r.claim_status ?? 'not approved'}: a data issue is open until the claim is approved or the sentence is changed.` : undefined)
}
</script>

<template>
  <section class="panel panel-pad" data-testid="claim-suggestions">
    <div class="head">
      <div class="section-label">Suggested claims<template v-if="open.length"> ({{ open.length }})</template></div>
      <button class="btn sm" :disabled="finding || !session.can('narrative')" :title="session.can('narrative') ? undefined : session.whyNot('narrative')"
        data-testid="find-claims" @click="find"><Megaphone class="ico" aria-hidden="true" />{{ finding ? 'Reading…' : 'Find claims' }}</button>
    </div>
    <p class="caption intro">The model names sentences where this document makes an environmental or performance claim and matches them to the claim register. Nothing enters the register until you decide.</p>
    <div v-if="finding" class="caption" role="status">Reading the document; this can take a little while.</div>
    <div v-else-if="searched && !open.length" class="caption">No new claims found.</div>

    <ul v-if="open.length" class="items">
      <li v-for="s in open" :key="s.id" class="item" data-testid="claim-suggestion">
        <span class="claim">{{ s.claim }}</span>
        <span v-if="s.existing" class="caption match" data-testid="claim-match">
          matches <RouterLink :to="{ name: 'claims', query: { claim: s.existing } }">{{ s.existing }}</RouterLink>
          <span class="status-text" :class="`fg-${st(s.claim_status).tone}`"><component :is="st(s.claim_status).icon" aria-hidden="true" />{{ s.claim_status ?? 'unknown' }}</span>
          <span class="secondary">· {{ s.claim_text }}</span>
        </span>
        <span v-else class="caption">not in the claim register</span>
        <button type="button" class="quote-btn" data-testid="locate-claim" :aria-label="`Show “${s.quote}” in the document`" @click="emit('locate', s)">
          <blockquote class="quote" :title="s.quote"><Quote class="qi" aria-hidden="true" />{{ s.quote }}</blockquote>
          <span class="caption loc"><ArrowDownToLine class="loc-ico" aria-hidden="true" />{{ s.locator ?? 'show in the document' }}</span>
        </button>
        <div class="actions">
          <AuditButton v-if="s.existing" label="Confirm use" size="sm" variant="primary" testid="link-claim" confirm-label="Confirm use"
            :title="`Does this sentence use ${s.existing}?`" :description="`The document is listed as using ${s.existing} on the Claims page.${s.claim_status !== 'approved' ? ` ${s.existing} is ${s.claim_status}: a data issue stays open until the claim is approved or the sentence is changed.` : ''}`"
            :disabled="!session.can('narrative')" :disabled-reason="session.whyNot('narrative')" :action="r => decide(s, 'link', r)" />
          <AuditButton label="Propose claim" size="sm" :variant="s.existing ? 'default' : 'primary'" testid="propose-found-claim" confirm-label="Propose"
            :title="`Propose “${s.claim}”?`" description="It enters the claim register as pending, with this document and sentence as its source. The head of sustainability approves or rejects it."
            :disabled="!session.can('narrative')" :disabled-reason="session.whyNot('narrative')" :action="r => decide(s, 'propose', r)" />
          <AuditButton label="Reject" size="sm" variant="ghost" testid="reject-found-claim" reason-optional confirm-label="Reject"
            title="Not a claim?" description="It will not be suggested again for this document."
            :disabled="!session.can('narrative')" :disabled-reason="session.whyNot('narrative')" :action="r => decide(s, 'reject', r)" />
        </div>
      </li>
    </ul>

    <div v-if="decided.length" class="decided">
      <button class="link-btn" :aria-expanded="showDecided" data-testid="claims-decided-toggle" @click="showDecided = !showDecided">{{ summary }}</button>
      <ul v-if="showDecided" class="items">
        <li v-for="s in decided" :key="s.id" class="item done">
          <span class="claim">{{ s.claim }}</span>
          <span class="caption">{{ STATUS[s.status] }}<template v-if="s.claim_id"> <RouterLink :to="{ name: 'claims', query: { claim: s.claim_id } }">{{ s.claim_id }}</RouterLink> ({{ s.claim_status }})</template>
            by {{ s.decided_by }}<template v-if="s.reason">: “{{ s.reason }}”</template></span>
        </li>
      </ul>
    </div>
  </section>
</template>

<style scoped>
.head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); }
.ico { width: 14px; height: 14px; margin-right: 4px; }
.intro { margin: var(--space-1) 0 var(--space-2); }
.items { list-style: none; margin: 0; padding: 0; }
.item { display: flex; flex-direction: column; gap: 4px; padding: var(--space-2) 0; border-top: 1px solid var(--border-subtle); }
.claim { font-weight: var(--font-weight-semibold); }
.match { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; }
.status-text { display: inline-flex; align-items: center; gap: 2px; }
.status-text :deep(svg) { width: 12px; height: 12px; }
.secondary { color: var(--text-secondary); }
.fg-error { color: var(--status-error-fg); }
.fg-warning { color: var(--status-warning-fg); }
.fg-success { color: var(--status-success-fg); }
.fg-neutral { color: var(--status-neutral-fg); }
.quote { position: relative; margin: 0; padding: 4px 8px 4px 22px; border-left: 2px solid var(--border-default); background: var(--bg-muted); font-size: var(--font-size-xs); color: var(--text-secondary); display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.qi { position: absolute; left: 6px; top: 6px; width: 12px; height: 12px; color: var(--icon-default); }
.actions { display: flex; gap: var(--space-1); flex-wrap: wrap; margin-top: 2px; }
.quote-btn { display: flex; flex-direction: column; gap: 4px; padding: 0; font: inherit; color: inherit; text-align: left; background: none; border: 0; cursor: pointer; }
.quote-btn:hover .loc, .quote-btn:focus-visible .loc { color: var(--text-link); }
.quote-btn:hover .quote { border-left-color: var(--action-primary); }
.quote-btn:focus-visible { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: 2px; }
.loc { display: inline-flex; align-items: center; gap: 4px; }
.loc-ico { width: 12px; height: 12px; }
.decided { margin-top: var(--space-2); }
.link-btn { font: inherit; font-size: var(--font-size-sm); color: var(--text-link); background: none; border: 0; padding: 0; cursor: pointer; }
.done .claim { font-weight: var(--font-weight-regular, 400); }
</style>
