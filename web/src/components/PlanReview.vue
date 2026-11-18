<script setup lang="ts">
// Content plan review (plan 3.5 step 2, S5c): "Proposed statements" card (drag handle / move, number, KindTag + intent,
// "Bound to" chips, qualifier line, plan flag box with actions, delete) and a side column with the Request summary
// and Plan checks ("Write draft"). Statements can be reordered, edited, removed or added from the narrative's fact
// references; "Save plan and re-check" re-runs the backend checks. The plan's items are statements (what the text
// will say); "claim" means only the claim register's wordings (the 'claim' check blocks unapproved ones).
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useQueries } from '@tanstack/vue-query'
import { ArrowUp, ArrowDown, Trash2, Plus, Flag, Ban, GripVertical, CheckCircle2, Briefcase } from 'lucide-vue-next'
import { get, put } from '@/api/client'
import type { EvidenceResolved, Narrative, PlannedStatement } from '@/api/types'
import { useUi } from '@/stores/ui'
import { resolvedStatus } from '@/lib/citedText'
import { parseMarker } from '@/lib/markers'
import ValueCell from './ValueCell.vue'
import ProjectChip from './ProjectChip.vue'
import StatusBadge from './StatusBadge.vue'
import EntityChip from './EntityChip.vue'
import { useNarrativeTemplates, lengthLabel, LANGUAGES } from '@/composables/useNarrativeTemplates'
import { t } from '@/strings'

const props = defineProps<{ narrative: Narrative; canEdit: boolean }>()
const emit = defineEmits<{ saved: [Narrative]; draft: [] }>()
const ui = useUi()
const router = useRouter()
const { templateName } = useNarrativeTemplates()

const KINDS = ['value', 'comparison', 'change', 'trend', 'share'] as const
const AUDIENCES: Record<string, string> = { customer: 'customer', report: 'report / auditor', management: 'management' }
const statements = ref<PlannedStatement[]>([])
watch(() => props.narrative.plan, p => { statements.value = JSON.parse(JSON.stringify(p ?? [])) }, { immediate: true })
const dirty = computed(() => JSON.stringify(statements.value) !== JSON.stringify(props.narrative.plan ?? []))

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
function chipStatus(r: { marker: string; data?: EvidenceResolved }) {
  return r.data ? resolvedStatus(r.marker, r.data.qualifiers, r.data.status) : null
}
/** "2025 (FAT) · ISO 3046 · measured · company level" from the first bound value */
function qualLine(c: PlannedStatement) {
  const lines = c.bindings.map(b => resolved(b)?.data?.qualifiers).filter(Boolean) as Record<string, string>[]
  if (!lines.length) return ''
  const q = lines[0]
  return [q.period, q.method, q.basis, q.project ?? t.scope.company].filter(Boolean).join('  ·  ')
}

const flagsFor = (id: string) => (props.narrative.plan_flags ?? []).filter(f => f.statement === id)
const isBlocked = (id: string) => flagsFor(id).some(f => f.check === 'claim')
const generalFlags = computed(() => (props.narrative.plan_flags ?? []).filter(f => !f.statement))
const blocked = computed(() => (props.narrative.plan_flags ?? []).some(f => f.check === 'claim') && !dirty.value)
const planFlags = computed(() => (props.narrative.plan_flags ?? []).filter(f => f.check !== 'claim'))
const blockedStatements = computed(() => statements.value.filter(c => isBlocked(c.id)))
const readyStatements = computed(() => statements.value.filter(c => !flagsFor(c.id).length))
const projectBound = computed(() => book.value.filter(m => { const p = parseMarker(m); return p?.kind === 'fact' && !!p.project }).length)

function move(i: number, d: number) {
  const c = [...statements.value]
  const [x] = c.splice(i, 1)
  c.splice(i + d, 0, x)
  statements.value = c
}
function remove(i: number) { statements.value = statements.value.filter((_, j) => j !== i) }

const adding = ref(false)
const draftStatement = ref<PlannedStatement>({ id: '', kind: 'value', bindings: [], intent: '' })
function add() {
  const n = statements.value.length + 1
  let id = `p${n}`
  while (statements.value.some(c => c.id === id)) id = `${id}b`
  statements.value = [...statements.value, { ...draftStatement.value, id }]
  draftStatement.value = { id: '', kind: 'value', bindings: [], intent: '' }
  adding.value = false
}

const saving = ref(false)
async function save() {
  saving.value = true
  try {
    const n = await put<Narrative>(`/narratives/${props.narrative.id}/plan`, { statements: statements.value })
    emit('saved', n)
    ui.toast('success', n.plan_flags?.length ? `Plan saved with ${n.plan_flags.length} flag(s)` : 'Plan saved, no flags')
  } catch (e) { ui.fail(e) } finally { saving.value = false }
}
const CHECK_HELP: Record<string, string> = {
  C1: 'method mismatch', C2: 'needs a computed change', C4: 'needs a hedge or label', claim: 'unapproved claim', binding: 'unknown reference', plan: 'planning',
}
</script>

<template>
  <div class="plan-body" data-testid="plan-review">
    <div class="statements-card">
      <div class="card-head">
        <span class="card-title">Proposed statements</span>
        <span class="caption">{{ statements.length }} statement{{ statements.length === 1 ? '' : 's' }}{{ canEdit ? ' · move to reorder' : '' }}</span>
      </div>
      <div v-for="f in generalFlags" :key="f.id" class="flag-box err" role="alert"><Flag class="ico" />{{ f.message }}</div>
      <div v-if="!statements.length" class="empty">The plan has no statements.</div>
      <ol class="statements">
        <li v-for="(c, i) in statements" :key="c.id + i" class="statement" :class="{ blocked: isBlocked(c.id) }" data-testid="statement">
          <component :is="isBlocked(c.id) ? Ban : GripVertical" class="ico handle" aria-hidden="true" />
          <span class="num">{{ i + 1 }}</span>
          <div class="main">
            <div class="statement-head">
              <select v-model="c.kind" class="kind-tag kind-select" :disabled="!canEdit" aria-label="Statement kind"><option v-for="k in KINDS" :key="k" :value="k">{{ k.toUpperCase() }}</option></select>
              <textarea v-model="c.intent" class="intent" rows="1" :disabled="!canEdit" aria-label="Intent" />
            </div>
            <div v-if="isBlocked(c.id)" class="blocked-line"><Ban class="ico" />blocked · {{ flagsFor(c.id).find(f => f.check === 'claim')?.message }}</div>
            <div v-else class="bound">
              <span class="caption">Bound to</span>
              <template v-for="b in c.bindings" :key="b">
                <ValueCell v-if="resolved(b)?.data" :value="resolved(b)!.data!.value" :unit="resolved(b)!.data!.unit" :marker="resolved(b)!.marker"
                  :status="chipStatus(resolved(b)!)" from="content plan" :title="resolved(b)!.data!.label" />
                <span v-else-if="resolved(b)" class="cite st-pending">…</span>
                <span v-else class="badge tone-error">unknown reference {{ b }}</span>
              </template>
            </div>
            <div v-if="qualLine(c) && !isBlocked(c.id)" class="caption">{{ qualLine(c) }}</div>
            <div v-for="f in flagsFor(c.id).filter(x => x.check !== 'claim')" :key="f.id" class="flag-box" data-testid="plan-flag">
              <div class="flag-text"><Flag class="ico" aria-hidden="true" /><span>{{ f.check }} · {{ CHECK_HELP[f.check] ?? 'check' }}: {{ f.message.replace(/\.?\s*$/, '.') }}
                <template v-if="f.check !== 'binding'"> Rebind, remove, or keep and disclose the difference in the intent.</template></span></div>
              <div v-if="canEdit" class="flag-actions"><button class="btn" @click="remove(i)">Remove</button></div>
            </div>
            <div v-if="isBlocked(c.id)" class="flag-box err" data-testid="plan-flag">
              <span>A rejected or unapproved claim cannot be added to a narrative. Remove this statement to continue.</span>
              <div class="flag-actions">
                <button v-if="canEdit" class="btn" @click="remove(i)">Remove</button>
                <button class="btn ghost" @click="router.push({ name: 'claims' })">Request claim review</button>
              </div>
            </div>
          </div>
          <div v-if="canEdit" class="statement-tools">
            <button class="icon-btn" :disabled="i === 0" aria-label="Move up" @click="move(i, -1)"><ArrowUp /></button>
            <button class="icon-btn" :disabled="i === statements.length - 1" aria-label="Move down" @click="move(i, 1)"><ArrowDown /></button>
            <button class="icon-btn" aria-label="Remove statement" data-testid="remove-statement" @click="remove(i)"><Trash2 /></button>
          </div>
        </li>
      </ol>

      <div v-if="canEdit" class="add">
        <button v-if="!adding" class="add-row" @click="adding = true"><Plus class="ico" />Add statement from the narrative's values</button>
        <div v-else class="add-form">
          <div class="row"><span class="label">New statement</span>
            <select v-model="draftStatement.kind" class="select" aria-label="Kind"><option v-for="k in KINDS" :key="k" :value="k">{{ k }}</option></select></div>
          <textarea v-model="draftStatement.intent" class="textarea" rows="2" placeholder="What the sentence should say" aria-label="Intent" />
          <label class="field"><span>Values (from this narrative's fact references)</span>
            <select v-model="draftStatement.bindings" class="select multi" multiple size="6">
              <option v-for="r in refs" :key="r.ref" :value="r.ref">{{ r.ref }} · {{ evidence[Number(r.ref.slice(1)) - 1]?.data?.label ?? r.marker }}</option>
            </select></label>
          <div class="row"><button class="btn primary" :disabled="!draftStatement.intent.trim() || !draftStatement.bindings.length" @click="add">Add</button>
            <button class="btn ghost" @click="adding = false">{{ t.common.cancel }}</button></div>
        </div>
      </div>
    </div>

    <aside class="side">
      <!-- Request summary -->
      <section class="side-card">
        <div class="card-title">Request</div>
        <dl class="kv">
          <dt>Audience</dt><dd>{{ AUDIENCES[narrative.audience] ?? narrative.audience }}</dd>
          <dt>Template</dt><dd :class="{ muted: !narrative.template_id }" data-testid="req-template">{{ templateName(narrative.template_id) ?? 'none' }}</dd>
          <dt>Entities</dt><dd class="chips" data-testid="req-entities"><EntityChip v-for="e in narrative.entities ?? []" :key="e" :id="e" />
            <span v-if="!narrative.entities?.length" class="muted">from the topic</span></dd>
          <dt>Project</dt><dd><ProjectChip v-if="narrative.project_id" :id="narrative.project_id" /><StatusBadge v-else status="company" /></dd>
          <dt>Length</dt><dd data-testid="req-length">{{ lengthLabel(narrative.length ?? 'medium') }}</dd>
          <dt>Language</dt><dd>{{ LANGUAGES[narrative.language ?? 'en'] ?? narrative.language }}</dd>
        </dl>
      </section>
      <!-- Plan checks -->
      <section class="side-card">
        <div class="card-title">Plan checks</div>
        <div class="check"><Flag class="ico" />{{ planFlags.length }} plan flag{{ planFlags.length === 1 ? '' : 's' }} open<template v-if="planFlags.length"> ({{ [...new Set(planFlags.map(f => f.check))].join(', ') }})</template></div>
        <div class="check"><Ban class="ico" />{{ blockedStatements.length }} statement{{ blockedStatements.length === 1 ? '' : 's' }} blocked</div>
        <div class="check"><CheckCircle2 class="ico" />{{ readyStatements.length }} statement{{ readyStatements.length === 1 ? '' : 's' }} ready</div>
        <div v-if="projectBound" class="check"><Briefcase class="ico" />{{ projectBound }} project assumption{{ projectBound === 1 ? '' : 's' }} used</div>
        <p class="caption">A statement kept with a flag must disclose the difference in the text. Blocked statements are left out of the draft.</p>
        <div v-if="dirty" class="caption">Save the plan before writing.</div>
        <div v-else-if="blocked" class="caption err-text">An unapproved claim blocks the draft.</div>
        <div class="side-actions">
          <button v-if="canEdit && dirty" class="btn" :disabled="saving" data-testid="save-plan" @click="save">Save plan and re-check</button>
          <button v-else-if="canEdit" class="btn" disabled data-testid="save-plan">Save plan and re-check</button>
          <button v-if="canEdit" class="btn primary" :disabled="dirty || blocked || !statements.length" data-testid="write-draft" @click="emit('draft')">Write draft</button>
        </div>
      </section>
    </aside>
  </div>
</template>

<style scoped>
.plan-body { display: grid; grid-template-columns: minmax(0, 816px) 320px; gap: var(--space-4); align-items: start; }
@media (max-width: 1200px) { .plan-body { grid-template-columns: minmax(0, 1fr); } }
.ico { width: 16px; height: 16px; flex: none; }
.statements-card, .side-card { background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
.card-head { display: flex; align-items: baseline; gap: var(--space-2); padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--border-subtle); }
.statements { list-style: none; margin: 0; padding: 0; }
/* statement row: padding 10 16, handle 16, number, main column, delete icon button */
.statement { display: flex; align-items: flex-start; gap: var(--space-3); padding: 10px var(--space-4); border-bottom: 1px solid var(--border-subtle); }
.handle { color: var(--icon-default); margin-top: 2px; }
.statement.blocked .handle { color: var(--status-error-fg); }
.num { width: 8px; font-weight: var(--font-weight-semibold); line-height: 20px; }
.main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 6px; }
.statement-head { display: flex; align-items: flex-start; gap: var(--space-2); }
.kind-select { appearance: none; -webkit-appearance: none; height: 18px; cursor: pointer; font-family: inherit; margin-top: 1px; }
.kind-select:disabled { cursor: default; }
.intent { flex: 1; min-width: 0; font: inherit; color: var(--text-primary); background: transparent; border: 1px solid transparent; border-radius: var(--radius-sm); padding: 0 4px; resize: none; field-sizing: content; line-height: 20px; }
.intent:hover:not(:disabled) { border-color: var(--border-subtle); }
.intent:focus { outline: var(--border-width-focus) solid var(--focus-ring); }
.bound { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.blocked-line { display: flex; align-items: center; gap: 6px; color: var(--status-error-fg); font-weight: var(--font-weight-semibold); }
.blocked-line .ico { width: 14px; height: 14px; }
/* plan flag box: warning tint, flag icon, message, action buttons */
.flag-box { display: flex; flex-direction: column; gap: var(--space-2); padding: 10px var(--space-3); background: var(--status-warning-bg); border: 1px solid var(--status-warning-border); border-radius: var(--radius-sm); }
.flag-box.err { background: var(--status-error-bg); border-color: var(--status-error-border); }
.flag-text { display: flex; gap: var(--space-2); align-items: flex-start; }
.flag-text .ico { color: var(--status-warning-fg); margin-top: 2px; }
.flag-actions { display: flex; gap: var(--space-2); }
.statement-tools { display: flex; gap: 0; }
.add { padding: var(--space-3) var(--space-4); }
.add-row { display: inline-flex; align-items: center; gap: 6px; font: inherit; color: var(--text-link); background: none; border: 0; cursor: pointer; padding: 0; }
.add-form { display: flex; flex-direction: column; gap: var(--space-2); }
.multi { height: auto; padding: var(--space-1); }
.side { display: flex; flex-direction: column; gap: var(--space-4); }
.side-card { padding: var(--space-3) var(--space-4); display: flex; flex-direction: column; gap: var(--space-2); }
.side-card .kv { grid-template-columns: 80px 1fr; gap: var(--space-2); }
.side-card .kv dt { font-size: var(--font-size-sm); color: var(--text-tertiary); }
.side-card .kv dd.chips { display: flex; flex-wrap: wrap; gap: var(--space-1); }
.side-card .kv dd.muted, .side-card .kv .muted { color: var(--text-tertiary); }
.check { display: flex; align-items: center; gap: var(--space-2); }
.check .ico { color: var(--icon-default); }
.side-actions { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.err-text { color: var(--status-error-fg); }
.empty { padding: var(--space-6); }
</style>
