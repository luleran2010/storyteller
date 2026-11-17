<script setup lang="ts">
// Text with citation chips and sentence flags (plan 4.2). Used in chat answers and narrative drafts.
// Chips follow ST / CitationChip, flags ST / FlaggedSentence, tooltips ST / QualifierTooltip and ST / FlagTooltip.
import { computed, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Flag } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { CitationReport, ConsistencyReport, FactRef, TraceRow } from '@/api/types'
import { buildCited, type Chip } from '@/lib/citedText'
import { fullValue } from '@/lib/format'
import { useEvidence } from '@/composables/useEvidence'
import { t } from '@/strings'
import StatusBadge from './StatusBadge.vue'

const props = defineProps<{
  text: string
  citations?: CitationReport | null
  consistency?: ConsistencyReport | null
  facts?: Record<string, FactRef> | null
  /** turn or narrative id: sentence flags open as flag:<owner>/<flag_id> */
  owner?: string | null
  /** where the panel says the evidence was opened from */
  from?: string
}>()

const evidence = useEvidence()
// stale traces colour their chips (plan 4.2); the list is shared and cached
const stale = useQuery({ queryKey: ['calcs', { status: 'stale' }], queryFn: () => get<TraceRow[]>('/calcs', { status: 'stale' }), staleTime: 60_000 })
const staleSet = computed(() => new Set((stale.data.value ?? []).map(r => r.trace_id)))

const out = computed(() => buildCited({
  text: props.text, citations: props.citations, consistency: props.consistency, facts: props.facts,
  staleTraces: staleSet.value,
}))

/** true when the text has numbers that are not verified against a source (S2c footnote) */
const hasUnverified = computed(() => out.value.chips.some(c => c.kind === 'uncited' || c.status === 'unverified'))
defineExpose({ hasUnverified })

const tip = ref<{ x: number; y: number; chip?: Chip; flag?: number } | null>(null)

function target(e: Event) { return (e.target as HTMLElement).closest<HTMLElement>('[data-chip], [data-flag]') }

function onClick(e: MouseEvent) {
  const el = target(e)
  if (!el) return
  if (el.dataset.chip !== undefined) {
    const chip = out.value.chips[Number(el.dataset.chip)]
    if (chip?.marker) evidence.open(chip.marker, props.from)
  } else if (el.dataset.flag !== undefined && props.owner) {
    const g = out.value.flags[Number(el.dataset.flag)]
    if (g) evidence.open(`flag:${props.owner}/${g.ids[0]}`, props.from)
  }
}

function onOver(e: MouseEvent | FocusEvent) {
  const el = target(e)
  if (!el) { tip.value = null; return }
  const r = el.getBoundingClientRect()
  const pos = { x: Math.min(r.left, window.innerWidth - 320), y: r.bottom + 6 }
  if (el.dataset.chip !== undefined) tip.value = { ...pos, chip: out.value.chips[Number(el.dataset.chip)] }
  else if (el.dataset.flag !== undefined) tip.value = { ...pos, flag: Number(el.dataset.flag) }
}

const QUAL_ORDER = ['period', 'method', 'scope', 'basis', 'entity', 'project', 'location']
function qualRows(q?: Record<string, string>) {
  if (!q) return []
  return QUAL_ORDER.filter(k => q[k]).map(k => [t.qualifiers[k] ?? k, q[k]])
}
</script>

<template>
  <div class="cited prose" @click="onClick" @mouseover="onOver" @mouseleave="tip = null" @focusin="onOver" @focusout="tip = null"
    v-html="out.html" />
  <Teleport to="body">
    <div v-if="tip" class="cite-tip" :class="{ flag: tip.flag !== undefined }" role="tooltip"
      :style="{ left: tip.x + 'px', top: tip.y + 'px' }">
      <!-- ST / QualifierTooltip: value + status badge, qualifier list, hint -->
      <template v-if="tip.chip">
        <div class="tip-head">
          <span class="tip-value">{{ tip.chip.value ? fullValue(tip.chip.value, tip.chip.unit) : tip.chip.text }}</span>
          <StatusBadge v-if="tip.chip.status !== 'document'" :status="tip.chip.status" />
        </div>
        <div v-if="tip.chip.label" class="tip-label">{{ tip.chip.label }}</div>
        <div v-if="tip.chip.kind === 'uncited'" class="tip-label">Not verified against a source.</div>
        <div v-if="tip.chip.status === 'pending'" class="tip-label">Resolving the reference…</div>
        <div v-if="tip.chip.message" class="msg">{{ tip.chip.message }}</div>
        <dl v-if="qualRows(tip.chip.qualifiers).length" class="quals">
          <template v-for="[k, v] in qualRows(tip.chip.qualifiers)" :key="k"><dt>{{ k }}</dt><dd>{{ v }}</dd></template>
        </dl>
        <div v-if="tip.chip.marker" class="tip-hint">Click to open the evidence</div>
      </template>
      <!-- ST / FlagTooltip: flag icon + check, message, link -->
      <template v-else-if="tip.flag !== undefined && out.flags[tip.flag]">
        <div v-for="f in out.flags[tip.flag].flags" :key="f.id" class="flag-msg">
          <div class="tip-check"><Flag aria-hidden="true" />{{ f.check }} · {{ t.checks[f.check] ?? 'Sentence check' }}</div>
          <div class="tip-text">{{ f.message }}</div>
          <div v-if="f.override" class="tip-label">Overridden by {{ f.override.user }}: {{ f.override.reason }}</div>
        </div>
        <div v-if="owner" class="tip-link">Open in evidence panel</div>
      </template>
    </div>
  </Teleport>
</template>

<style>
/* chip styles (ST / CitationChip) live in theme/base.css; flags and tooltips are built outside Vue's template, so these styles are global */
/* ST / FlaggedSentence: 2 px dotted underline (status.warning.fg; border.strong once overridden) plus a flag icon */
.cited .flagged { text-decoration: underline dotted var(--status-warning-fg); text-decoration-thickness: 2px; text-underline-offset: 5px; }
.cited .flagged.overridden { text-decoration-color: var(--border-strong); }
.cited .flag-btn {
  display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; margin-left: 4px; padding: 0;
  vertical-align: -3px; color: var(--status-warning-fg); background: none; border: 0; border-radius: var(--radius-sm); cursor: pointer;
}
.cited .flag-btn svg { width: 16px; height: 16px; }
.cited .flag-btn:hover { background: var(--status-warning-bg); }
.cited .flag-btn.overridden { color: var(--border-strong); }
/* ST / QualifierTooltip (260) and ST / FlagTooltip (300): radius 8, padding 10 12, shadow 0 4 16 / 16 % */
.cite-tip {
  position: fixed; z-index: 200; width: 260px; padding: 10px var(--space-3); pointer-events: none;
  display: flex; flex-direction: column; gap: var(--space-2);
  background: var(--bg-surface); color: var(--text-primary); border: 1px solid var(--border-default);
  border-radius: var(--radius-md); box-shadow: 0 4px 16px rgb(0 0 0 / 0.16); font-size: var(--font-size-xs); line-height: 1.33;
}
.cite-tip.flag { width: 300px; gap: 6px; }
.cite-tip .tip-head { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
.cite-tip .tip-value { font-size: var(--font-size-sm); line-height: 20px; font-weight: var(--font-weight-semibold); }
.cite-tip .tip-label, .cite-tip .tip-hint { color: var(--text-tertiary); }
.cite-tip .quals { display: grid; grid-template-columns: 64px 1fr; gap: 2px var(--space-2); margin: 0; }
.cite-tip dt { color: var(--text-tertiary); }
.cite-tip dd { margin: 0; color: var(--text-primary); }
.cite-tip .msg { color: var(--status-error-fg); }
.cite-tip .tip-check { display: flex; align-items: center; gap: 6px; font-size: var(--font-size-sm); line-height: 20px; font-weight: var(--font-weight-semibold); color: var(--status-warning-fg); }
.cite-tip .tip-check svg { width: 16px; height: 16px; }
.cite-tip .tip-text { color: var(--text-secondary); }
.cite-tip .tip-link { color: var(--text-link); font-weight: var(--font-weight-semibold); }
.cite-tip .flag-msg { display: flex; flex-direction: column; gap: 6px; }
.cite-tip .flag-msg + .flag-msg { padding-top: 6px; border-top: 1px solid var(--border-subtle); }
</style>
