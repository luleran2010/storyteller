<script setup lang="ts">
// Suggested facts (document page): the model proposes figures the document states beyond its type's rules; each comes
// with the verbatim quote it was read from. Nothing becomes a fact until a person decides: Accept (a fact of this
// document), Make rule (read this attribute from every document of the type; profile right) or Reject. Every decision
// is an AuditButton (reason, audit entry; optional for Reject). A figure that agrees with the value in use is not
// suggested; one that disagrees shows the value in use as a conflict. It can still be accepted: the conflict then
// becomes a data issue at once.
import { computed, ref } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Sparkles, Quote, ArrowDownToLine, AlertTriangle } from 'lucide-vue-next'
import { get, post } from '@/api/client'
import type { FactSuggestion, FactSuggestionResult } from '@/api/types'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { basename, formatValue } from '@/lib/format'
import AuditButton from './AuditButton.vue'
import { t } from '@/strings'

const props = defineProps<{ docId: string; docType: string }>()
// the document page scrolls to the quote and marks the value (the suggestion is not highlighted in the text yet)
const emit = defineEmits<{ locate: [FactSuggestion] }>()
const session = useSession()
const ui = useUi()
const qc = useQueryClient()

const key = computed(() => ['fact-suggestions', props.docId])
const q = useQuery({ queryKey: key, queryFn: () => get<FactSuggestion[]>('/fact-suggestions', { doc: props.docId }) })
const open = computed(() => (q.data.value ?? []).filter(s => s.status === 'open'))
const decided = computed(() => (q.data.value ?? []).filter(s => s.status !== 'open'))
const showDecided = ref(false)
const STATUS: Record<string, string> = { accepted: 'accepted as fact', rule: 'made a rule', rejected: 'rejected' }
const summary = computed(() => {
  const n = (s: string) => decided.value.filter(x => x.status === s).length
  return [['accepted', n('accepted')], ['made a rule', n('rule')], ['rejected', n('rejected')]]
    .filter(([, c]) => c).map(([l, c]) => `${c} ${l}`).join(' · ')
})

const finding = ref(false)
const searched = ref(false)
async function find() {
  finding.value = true
  try {
    const out = await post<FactSuggestion[]>('/fact-suggestions', { doc_id: props.docId })
    qc.setQueryData(key.value, out)
    searched.value = true
    const n = out.filter(s => s.status === 'open').length
    ui.toast(n ? 'success' : 'info', n ? `${n} figure${n === 1 ? '' : 's'} found` : 'No new figures found',
      n ? 'Check each against the document before you accept it.' : undefined)
  } catch (e) { ui.toast('error', 'Could not find facts', (e as Error).message) } finally { finding.value = false }
}

const inUse = (s: FactSuggestion) => s.conflict
  ? `${formatValue(s.conflict.value, s.conflict.unit)} ${s.conflict.manual ? '(a manual value)' : s.conflict.source ? `from ${basename(s.conflict.source)}${s.conflict.locator ? `, ${s.conflict.locator}` : ''}` : ''}`.trim()
  : ''
function acceptText(s: FactSuggestion) {
  const base = 'It becomes a fact of this document, with the quote as its source. Calculations that use it are marked stale.'
  if (!s.conflict) return base
  return s.conflict.manual
    ? `${base} The value in use, ${inUse(s)}, is a manual value and stays in use; this one is kept as an alternative.`
    : `${base} It disagrees with the value in use, ${inUse(s)}: a data issue is opened for the conflict, and the source rules decide which value is used.`
}

async function decide(s: FactSuggestion, decision: 'accept' | 'rule' | 'reject', reason: string) {
  const r = await post<FactSuggestionResult>(`/fact-suggestions/${s.id}/${decision}`, { reason })
  qc.invalidateQueries({ queryKey: key.value })
  qc.invalidateQueries({ queryKey: ['document', props.docId] })
  qc.invalidateQueries({ queryKey: ['issues'] })
  qc.invalidateQueries({ queryKey: ['overview'] })
  const issues = r.issues?.length ? `${r.issues.length} data issue${r.issues.length === 1 ? '' : 's'} open for ${r.issues.length === 1 ? 'this value' : 'these values'}` : ''
  const stale = r.stale.length ? `${r.stale.length} calculation(s) are now stale` : ''
  if (decision === 'accept') ui.toast(issues ? 'info' : 'success', `${s.key} is now a fact`, [issues, stale].filter(Boolean).join('; ') || undefined)
  if (decision === 'rule') ui.toast(issues ? 'info' : 'success', `Rule added for ${props.docType} documents`, [`${r.facts_added} fact(s) read from them now`, issues, stale].filter(Boolean).join('; ') + '.')
}
</script>

<template>
  <section class="panel panel-pad" data-testid="fact-suggestions">
    <div class="head">
      <div class="section-label">Suggested facts<template v-if="open.length"> ({{ open.length }})</template></div>
      <button class="btn sm" :disabled="finding || !session.can('override')" :title="session.can('override') ? undefined : session.whyNot('override')"
        data-testid="find-facts" @click="find"><Sparkles class="ico" aria-hidden="true" />{{ finding ? 'Reading…' : 'Find facts' }}</button>
    </div>
    <p class="caption intro">The model proposes figures this document states beyond its rules. Each is checked against a quote from the document; nothing becomes a fact until you accept it.</p>
    <div v-if="finding" class="caption" role="status">Reading the document; this can take a little while.</div>
    <div v-else-if="searched && !open.length" class="caption">No new figures found.</div>

    <ul v-if="open.length" class="items">
      <li v-for="s in open" :key="s.id" class="item" data-testid="suggestion">
        <span class="caption mono key">{{ s.key }}</span>
        <span class="value">{{ formatValue(s.value, s.unit) }} <span class="label">{{ s.label }}</span></span>
        <div v-if="s.conflict" class="conflict" role="note" data-testid="suggestion-conflict">
          <AlertTriangle class="ci" aria-hidden="true" />
          <span>Conflict: the value in use is {{ inUse(s) }}.<template v-if="s.conflict.manual"> It is a manual value, so it stays in use.</template>
            <template v-else> Accepting opens a data issue.</template></span>
        </div>
        <button type="button" class="quote-btn" data-testid="locate-suggestion" :aria-label="`Show “${s.quote}” in the document`" @click="emit('locate', s)">
          <blockquote class="quote" :title="s.quote"><Quote class="qi" aria-hidden="true" />{{ s.quote }}</blockquote>
          <span class="caption loc"><ArrowDownToLine class="loc-ico" aria-hidden="true" />{{ s.locator ?? 'show in the document' }}</span>
        </button>
        <div class="actions">
          <AuditButton label="Accept" size="sm" variant="primary" testid="accept-suggestion" confirm-label="Accept as fact"
            :title="`Accept ${s.key} = ${formatValue(s.value, s.unit)}?`" :description="acceptText(s)"
            :disabled="!session.can('override')" :disabled-reason="session.whyNot('override')" :action="r => decide(s, 'accept', r)" />
          <AuditButton label="Make rule" size="sm" testid="rule-suggestion" confirm-label="Add rule"
            :title="`Read “${s.label}” from every ${docType} document?`"
            :description="`Adds the attribute to the company profile for ${docType} documents and reads it from each of them now. Every value is checked against a quote.`"
            :disabled="!session.can('profile')" disabled-reason="Only the head of sustainability or an admin can change how documents are read"
            :action="r => decide(s, 'rule', r)" />
          <AuditButton label="Reject" size="sm" variant="ghost" testid="reject-suggestion" reason-optional confirm-label="Reject"
            :title="`Reject ${s.key}?`" description="It will not be proposed again for this document."
            :disabled="!session.can('override')" :disabled-reason="session.whyNot('override')" :action="r => decide(s, 'reject', r)" />
        </div>
      </li>
    </ul>

    <div v-if="decided.length" class="decided">
      <button class="link-btn" :aria-expanded="showDecided" data-testid="decided-toggle" @click="showDecided = !showDecided">{{ summary }}</button>
      <ul v-if="showDecided" class="items">
        <li v-for="s in decided" :key="s.id" class="item done">
          <span class="caption mono key">{{ s.key }}</span>
          <span class="value">{{ formatValue(s.value, s.unit) }} <span class="label">{{ s.label }}</span></span>
          <span class="caption">{{ STATUS[s.status] }} by {{ s.decided_by }}<template v-if="s.reason">: “{{ s.reason }}”</template></span>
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
.key { word-break: break-all; }
.value { font-weight: var(--font-weight-semibold); }
.label { font-weight: var(--font-weight-regular, 400); color: var(--text-secondary); }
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
.conflict { display: flex; gap: 6px; align-items: flex-start; padding: 4px 8px; font-size: var(--font-size-xs); color: var(--status-warning-fg); background: var(--status-warning-bg); border: 1px solid var(--status-warning-border); border-radius: var(--radius-sm); }
.ci { width: 12px; height: 12px; flex: none; margin-top: 2px; }
.link-btn { font: inherit; font-size: var(--font-size-sm); color: var(--text-link); background: none; border: 0; padding: 0; cursor: pointer; }
.done .value { font-weight: var(--font-weight-regular, 400); }
</style>
