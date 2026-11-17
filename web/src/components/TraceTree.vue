<script setup lang="ts">
// The readable path from a headline down to its inputs (plan 3.4 Explanation tab). Built from the trace JSON, so every
// value is a clickable chip into the evidence panel (rule 1) instead of the plain text of /explain.
import { computed, ref } from 'vue'
import { ChevronDown, ChevronRight, FileText } from 'lucide-vue-next'
import ValueCell from './ValueCell.vue'
import StatusBadge from './StatusBadge.vue'
import { basename } from '@/lib/format'
import { useEvidence } from '@/composables/useEvidence'

export interface Step {
  id: string; label: string; value: string; unit: string; kind: string; formula?: string | null; legal_ref?: string | null
  depends_on?: string[]; notes?: string[]; evidence?: { source: string; locator?: string | null; status?: string }[]
  alternatives?: unknown[]; qualifiers?: Record<string, string>
}

const props = defineProps<{ traceId: string; steps: Record<string, Step>; stepId: string; depth?: number; projectKeys?: Set<string>; stale?: boolean }>()
const ev = useEvidence()
const depth = computed(() => props.depth ?? 0)
const step = computed(() => props.steps[props.stepId])
const open = ref(depth.value < 2)
const kids = computed(() => (step.value?.depends_on ?? []).filter(d => props.steps[d]))
const isProjectAssumption = computed(() => (step.value?.notes ?? []).some(n => {
  const key = /^fact (.+)$/.exec(n)?.[1]
  return key && props.projectKeys?.has(key)
}))
const basis = computed(() => step.value?.qualifiers?.basis)
</script>

<template>
  <li v-if="step" class="node">
    <div class="line">
      <button v-if="kids.length" class="btn link icon tog" :aria-expanded="open" :aria-label="open ? 'Collapse' : 'Expand'" @click="open = !open">
        <component :is="open ? ChevronDown : ChevronRight" class="ico" /></button>
      <span v-else class="tog" />
      <span class="label">{{ step.label }}</span>
      <span class="eq">=</span>
      <ValueCell :value="step.value" :unit="step.unit" :marker="`{{${traceId}::${step.id}}}`" from="trace explanation" :status="stale ? 'stale' : null" />
      <span class="caption kind">{{ step.kind }}</span>
      <StatusBadge v-if="isProjectAssumption" status="project_assumption" />
      <StatusBadge v-if="basis === 'what_if'" status="what_if" />
      <StatusBadge v-if="basis === 'assumption' || basis === 'estimated'" status="assumption" />
    </div>
    <div class="meta">
      <div v-if="step.formula" class="caption mono">formula: {{ step.formula }}</div>
      <div v-if="step.legal_ref" class="caption">reference: {{ step.legal_ref }}</div>
      <div v-for="(e, i) in step.evidence ?? []" :key="i" class="caption src">
        <FileText class="ico" />
        <button class="btn link sm" @click="ev.open(`[${e.source}${e.locator ? `#${e.locator}` : ''}]`, 'trace explanation')">{{ basename(e.source) }}{{ e.locator ? ` · ${e.locator}` : '' }}</button>
        <StatusBadge v-if="e.status && e.status !== 'current'" :status="e.status" />
      </div>
      <div v-for="n in (step.notes ?? []).filter(n => !n.startsWith('fact '))" :key="n" class="caption note">note: {{ n }}</div>
    </div>
    <ul v-if="open && kids.length" class="kids">
      <TraceTree v-for="k in kids" :key="k" :trace-id="traceId" :steps="steps" :step-id="k" :depth="depth + 1" :project-keys="projectKeys" :stale="stale" />
    </ul>
  </li>
</template>

<style scoped>
.node { list-style: none; }
.line { display: flex; align-items: center; gap: var(--space-2); min-height: 28px; flex-wrap: wrap; }
.tog { width: 24px; height: 24px; flex: none; }
.ico { width: 14px; height: 14px; flex: none; }
.eq { color: var(--text-tertiary); }
.kind { text-transform: lowercase; }
.meta { padding-left: 32px; display: flex; flex-direction: column; gap: 1px; }
.src { display: flex; align-items: center; gap: 4px; }
.src .btn { height: auto; padding: 0; }
.note { font-style: italic; }
.kids { margin: var(--space-1) 0 var(--space-2) 11px; padding-left: var(--space-4); border-left: 1px solid var(--border-subtle); }
</style>
