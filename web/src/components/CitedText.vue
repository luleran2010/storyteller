<script setup lang="ts">
// Text with citation chips and sentence flags (plan 4.2). Used in chat answers and narrative drafts.
import { computed, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { get } from '@/api/client'
import type { CitationReport, ConsistencyReport, FactRef, TraceRow } from '@/api/types'
import { buildCited, type Chip, CHIP_LABEL } from '@/lib/citedText'
import { fullValue } from '@/lib/format'
import { useEvidence } from '@/composables/useEvidence'
import { t } from '@/strings'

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
  const pos = { x: Math.min(r.left, window.innerWidth - 340), y: r.bottom + 6 }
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
    <div v-if="tip" class="cite-tip" role="tooltip" :style="{ left: tip.x + 'px', top: tip.y + 'px' }">
      <template v-if="tip.chip">
        <div class="label">{{ tip.chip.label ?? (tip.chip.kind === 'uncited' ? tip.chip.text : 'Source') }}</div>
        <div v-if="tip.chip.value" class="caption">{{ fullValue(tip.chip.value, tip.chip.unit) }}</div>
        <div v-if="tip.chip.kind === 'uncited'" class="caption">Not verified against a source.</div>
        <div v-if="tip.chip.status === 'pending'" class="caption">Resolving the reference…</div>
        <div v-if="tip.chip.message" class="msg">{{ tip.chip.message }}</div>
        <div v-if="CHIP_LABEL[tip.chip.status]" class="caption-strong">{{ CHIP_LABEL[tip.chip.status] }}</div>
        <dl v-if="qualRows(tip.chip.qualifiers).length" class="quals">
          <template v-for="[k, v] in qualRows(tip.chip.qualifiers)" :key="k"><dt>{{ k }}</dt><dd>{{ v }}</dd></template>
        </dl>
      </template>
      <template v-else-if="tip.flag !== undefined && out.flags[tip.flag]">
        <div v-for="f in out.flags[tip.flag].flags" :key="f.id" class="flag-msg">
          <div class="label">{{ f.check }} · {{ t.checks[f.check] ?? 'Sentence check' }}</div>
          <div>{{ f.message }}</div>
          <div v-if="f.override" class="caption">Overridden by {{ f.override.user }}: {{ f.override.reason }}</div>
        </div>
      </template>
    </div>
  </Teleport>
</template>

<style>
/* chips and flags are built outside Vue's template, so these styles are global */
.cited .cite {
  display: inline-flex; align-items: center; gap: 3px; padding: 0 5px; margin: 0 1px; line-height: 1.45;
  font: inherit; font-size: 0.94em; font-weight: var(--font-weight-semibold); font-variant-numeric: tabular-nums;
  border: 1px solid; border-radius: var(--radius-sm); cursor: pointer; vertical-align: baseline;
}
.cited .cite:hover { filter: brightness(0.96); text-decoration: none; }
.cited .cite:focus-visible { outline: 2px solid var(--focus-ring); outline-offset: 1px; }
.cited .cite svg { flex: none; }
.cited .cite-label { font-weight: var(--font-weight-regular); font-size: 0.86em; opacity: 0.9; }
.cited .st-current { color: var(--status-success-fg); background: var(--status-success-bg); border-color: var(--status-success-border); }
.cited .st-assumption { color: var(--text-secondary); background: var(--bg-muted); border-color: var(--border-default); }
.cited .st-project_assumption { color: var(--status-info-fg); background: var(--status-info-bg); border-color: var(--status-info-border); }
.cited .st-what_if { color: var(--status-purple-fg); background: var(--status-purple-bg); border-color: var(--status-purple-border); }
.cited .st-stale, .cited .st-expired { color: var(--status-warning-fg); background: var(--status-warning-bg); border-color: var(--status-warning-border); }
.cited .st-superseded { color: var(--text-secondary); background: var(--bg-muted); border-color: var(--border-default); text-decoration: line-through; }
.cited .st-mismatch { color: var(--status-error-fg); background: var(--status-error-bg); border-color: var(--status-error-border); }
.cited .st-unverified, .cited .st-pending { color: var(--text-disabled); background: transparent; border-color: var(--border-default); border-style: dashed; }
.cited .st-document { color: var(--text-link); background: transparent; border-color: var(--border-subtle); font-weight: var(--font-weight-regular); font-size: 0.82em; }
.cited span.cite { cursor: help; }
/* sentence flags: dotted underline plus an icon, never colour alone (plan 7) */
.cited .flagged { text-decoration: underline dotted var(--status-warning-fg); text-decoration-thickness: 2px; text-underline-offset: 4px; }
.cited .flagged.overridden { text-decoration-color: var(--border-default); }
.cited .flag-btn {
  display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; margin-left: 2px;
  vertical-align: text-bottom; color: var(--status-warning-fg); background: none; border: 0; border-radius: var(--radius-sm); cursor: pointer;
}
.cited .flag-btn:hover { background: var(--status-warning-bg); }
.cited .flag-btn.overridden { color: var(--text-disabled); }
.cite-tip {
  position: fixed; z-index: 200; max-width: 330px; padding: var(--space-2) var(--space-3); pointer-events: none;
  background: var(--bg-surface); color: var(--text-primary); border: 1px solid var(--border-default);
  border-radius: var(--radius-md); box-shadow: 0 6px 20px rgb(0 0 0 / 0.18); font-size: var(--font-size-xs);
}
.cite-tip .quals { display: grid; grid-template-columns: auto 1fr; gap: 1px var(--space-3); margin: var(--space-2) 0 0; }
.cite-tip dt { color: var(--text-tertiary); }
.cite-tip dd { margin: 0; font-weight: var(--font-weight-semibold); }
.cite-tip .msg { color: var(--status-error-fg); margin-top: 2px; }
.cite-tip .flag-msg + .flag-msg { margin-top: var(--space-2); padding-top: var(--space-2); border-top: 1px solid var(--border-subtle); }
</style>
