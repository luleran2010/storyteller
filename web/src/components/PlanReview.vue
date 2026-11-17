<script setup lang="ts">
// Content plan review (plan 3.5 step 2): each proposed claim with its kind, the values it binds (with qualifiers) and
// its plan-level flags (C1, C2, C4, unapproved claims) before any prose is written. Claims can be reordered, edited,
// removed or added from the narrative's fact references; "Save plan" re-runs the backend checks.
import { computed, ref, watch } from 'vue'
import { useQueries } from '@tanstack/vue-query'
import { ArrowUp, ArrowDown, Trash2, Plus, AlertTriangle, Ban } from 'lucide-vue-next'
import { get, put } from '@/api/client'
import type { EvidenceResolved, Narrative, PlannedClaim } from '@/api/types'
import { useUi } from '@/stores/ui'
import ValueCell from './ValueCell.vue'
import QualifierList from './QualifierList.vue'
import { t } from '@/strings'

const props = defineProps<{ narrative: Narrative; canEdit: boolean }>()
const emit = defineEmits<{ saved: [Narrative]; draft: [] }>()
const ui = useUi()

const KINDS = ['value', 'comparison', 'change', 'trend', 'share'] as const
const claims = ref<PlannedClaim[]>([])
watch(() => props.narrative.plan, p => { claims.value = JSON.parse(JSON.stringify(p ?? [])) }, { immediate: true })
const dirty = computed(() => JSON.stringify(claims.value) !== JSON.stringify(props.narrative.plan ?? []))

const book = computed(() => props.narrative.book ?? [])
const refs = computed(() => book.value.map((m, i) => ({ ref: `F${i + 1}`, marker: m })))
const evidence = useQueries({
  queries: computed(() => book.value.map(m => ({
    queryKey: ['evidence', m], queryFn: () => get<EvidenceResolved>('/evidence', { marker: m }), staleTime: 300_000, retry: false,
  }))),
})
function resolved(ref: string): { marker: string; data?: EvidenceResolved } | null {
  const i = Number(ref.slice(1)) - 1
  const m = book.value[i]
  return m ? { marker: m, data: evidence.value[i]?.data } : null
}

const flagsFor = (id: string) => (props.narrative.plan_flags ?? []).filter(f => f.claim === id)
const generalFlags = computed(() => (props.narrative.plan_flags ?? []).filter(f => !f.claim))
const blocked = computed(() => (props.narrative.plan_flags ?? []).some(f => f.check === 'claim') && !dirty.value)

function move(i: number, d: number) {
  const c = [...claims.value]
  const [x] = c.splice(i, 1)
  c.splice(i + d, 0, x)
  claims.value = c
}
function remove(i: number) { claims.value = claims.value.filter((_, j) => j !== i) }

const adding = ref(false)
const draftClaim = ref<PlannedClaim>({ id: '', kind: 'value', bindings: [], intent: '' })
function add() {
  const n = claims.value.length + 1
  let id = `c${n}`
  while (claims.value.some(c => c.id === id)) id = `${id}b`
  claims.value = [...claims.value, { ...draftClaim.value, id }]
  draftClaim.value = { id: '', kind: 'value', bindings: [], intent: '' }
  adding.value = false
}

const saving = ref(false)
async function save() {
  saving.value = true
  try {
    const n = await put<Narrative>(`/narratives/${props.narrative.id}/plan`, { claims: claims.value })
    emit('saved', n)
    ui.toast('success', n.plan_flags?.length ? `Plan saved with ${n.plan_flags.length} flag(s)` : 'Plan saved, no flags')
  } catch (e) { ui.fail(e) } finally { saving.value = false }
}
const CHECK_HELP: Record<string, string> = {
  C1: 'Mixed frames', C2: 'Needs a computed change', C4: 'Needs a hedge or label', claim: 'Unapproved claim', binding: 'Unknown reference', plan: 'Planning',
}
</script>

<template>
  <div class="plan stack" data-testid="plan-review">
    <div v-for="f in generalFlags" :key="f.id" class="banner tone-error" role="alert"><AlertTriangle class="ico" />{{ f.message }}</div>
    <div v-if="!claims.length" class="panel empty">The plan has no claims.</div>
    <ol class="claims">
      <li v-for="(c, i) in claims" :key="c.id + i" class="claim panel" :class="{ flagged: flagsFor(c.id).length, blocked: flagsFor(c.id).some(f => f.check === 'claim') }" data-testid="claim">
        <div class="row head">
          <span class="label">{{ i + 1 }}.</span>
          <select v-model="c.kind" class="select sm" :disabled="!canEdit" aria-label="Claim kind"><option v-for="k in KINDS" :key="k" :value="k">{{ k }}</option></select>
          <span class="caption mono">{{ c.id }}</span>
          <span class="spacer" />
          <template v-if="canEdit">
            <button class="btn link icon" :disabled="i === 0" aria-label="Move up" @click="move(i, -1)"><ArrowUp class="ico" /></button>
            <button class="btn link icon" :disabled="i === claims.length - 1" aria-label="Move down" @click="move(i, 1)"><ArrowDown class="ico" /></button>
            <button class="btn link icon" aria-label="Remove claim" data-testid="remove-claim" @click="remove(i)"><Trash2 class="ico" /></button>
          </template>
        </div>
        <textarea v-model="c.intent" class="textarea intent" rows="2" :disabled="!canEdit" aria-label="Intent" />
        <div class="bindings">
          <div v-for="b in c.bindings" :key="b" class="binding">
            <span class="caption mono">{{ b }}</span>
            <template v-if="resolved(b)">
              <span class="blabel">{{ resolved(b)!.data?.label ?? '…' }}</span>
              <ValueCell v-if="resolved(b)!.data" :value="resolved(b)!.data!.value" :unit="resolved(b)!.data!.unit" :marker="resolved(b)!.marker" from="content plan" />
              <QualifierList v-if="resolved(b)!.data" class="q" :qualifiers="resolved(b)!.data!.qualifiers" />
            </template>
            <span v-else class="badge tone-error">unknown reference</span>
          </div>
        </div>
        <div v-for="f in flagsFor(c.id)" :key="f.id" class="flag" :class="f.check === 'claim' ? 'tone-error' : 'tone-warning'" data-testid="plan-flag">
          <component :is="f.check === 'claim' ? Ban : AlertTriangle" class="ico" />
          <span><strong>{{ f.check }} · {{ CHECK_HELP[f.check] ?? 'Check' }}:</strong> {{ f.message }}
            <template v-if="f.check === 'claim'"> Remove this claim to continue.</template>
            <template v-else-if="f.check !== 'binding'"> Rebind, remove, or keep it and disclose the difference in the intent.</template></span>
        </div>
      </li>
    </ol>

    <div v-if="canEdit" class="add">
      <button v-if="!adding" class="btn" @click="adding = true"><Plus class="ico" />Add a claim</button>
      <div v-else class="panel panel-pad stack">
        <div class="row"><span class="label">New claim</span>
          <select v-model="draftClaim.kind" class="select" aria-label="Kind"><option v-for="k in KINDS" :key="k" :value="k">{{ k }}</option></select></div>
        <textarea v-model="draftClaim.intent" class="textarea" rows="2" placeholder="What the sentence should say" aria-label="Intent" />
        <label class="field"><span>Values (from this narrative's fact references)</span>
          <select v-model="draftClaim.bindings" class="select multi" multiple size="6">
            <option v-for="r in refs" :key="r.ref" :value="r.ref">{{ r.ref }} · {{ evidence[Number(r.ref.slice(1)) - 1]?.data?.label ?? r.marker }}</option>
          </select></label>
        <div class="row"><button class="btn primary sm" :disabled="!draftClaim.intent.trim() || !draftClaim.bindings.length" @click="add">Add</button>
          <button class="btn link sm" @click="adding = false">{{ t.common.cancel }}</button></div>
      </div>
    </div>

    <div class="row actions">
      <button v-if="canEdit" class="btn" :disabled="!dirty || saving" data-testid="save-plan" @click="save">Save plan and re-check</button>
      <span class="spacer" />
      <span v-if="dirty" class="caption">Save the plan before writing.</span>
      <span v-else-if="blocked" class="caption err-text">An unapproved claim blocks the draft.</span>
      <button v-if="canEdit" class="btn primary" :disabled="dirty || blocked || !claims.length" data-testid="write-draft" @click="emit('draft')">Write draft</button>
    </div>
  </div>
</template>

<style scoped>
.ico { width: 14px; height: 14px; flex: none; }
.claims { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-3); }
.claim { padding: var(--space-3) var(--space-4); display: flex; flex-direction: column; gap: var(--space-2); }
.claim.flagged { border-color: var(--status-warning-border); }
.claim.blocked { border-color: var(--status-error-border); }
.head { gap: var(--space-2); }
.select.sm { height: 26px; font-size: var(--font-size-xs); }
.intent { min-height: 48px; }
.bindings { display: flex; flex-direction: column; gap: var(--space-2); }
.binding { display: grid; grid-template-columns: 40px minmax(0, 1fr) auto; gap: var(--space-1) var(--space-3); align-items: baseline; padding: var(--space-2); background: var(--bg-muted); border-radius: var(--radius-sm); }
.binding .q { grid-column: 2 / 4; }
.blabel { font-size: var(--font-size-xs); }
.flag { display: flex; gap: var(--space-2); align-items: flex-start; padding: var(--space-2); border: 1px solid; border-radius: var(--radius-sm); font-size: var(--font-size-xs); }
.multi { height: auto; padding: var(--space-1); }
.banner { display: flex; gap: var(--space-2); align-items: center; padding: var(--space-2) var(--space-3); border: 1px solid; border-radius: var(--radius-md); }
.err-text { color: var(--status-error-fg); }
</style>
