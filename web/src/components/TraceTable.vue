<script setup lang="ts">
// Explanation tab (plan 3.4, S4a): the readable path from each headline down to its inputs as a tree table
// Step · Value · Formula or basis · Qualifiers. Built from the trace JSON, so every value is a chip into the evidence
// panel (rule 1); input rows name their source documents.
import { computed, reactive } from 'vue'
import { ChevronDown, ChevronRight } from 'lucide-vue-next'
import ValueCell from './ValueCell.vue'
import StatusBadge from './StatusBadge.vue'
import { basename } from '@/lib/format'
import { useEvidence } from '@/composables/useEvidence'

export interface Step {
  id: string; label: string; value: string; unit: string; kind: string; formula?: string | null; legal_ref?: string | null
  depends_on?: string[]; notes?: string[]; evidence?: { source: string; locator?: string | null; status?: string }[]
  alternatives?: unknown[]; qualifiers?: Record<string, string>
}

const props = defineProps<{ traceId: string; steps: Record<string, Step>; roots: string[]; frame: Record<string, string>; projectKeys?: Set<string>; stale?: boolean }>()
const ev = useEvidence()
const closed = reactive(new Set<string>())

interface Row { key: string; step: Step; depth: number; hasKids: boolean }
const rows = computed<Row[]>(() => {
  const out: Row[] = []
  const walk = (id: string, depth: number, path: string) => {
    const step = props.steps[id]
    if (!step) return
    const kids = (step.depends_on ?? []).filter(d => props.steps[d])
    const key = `${path}/${id}`
    // open by default for the first two levels, like the earlier tree
    const isOpen = !closed.has(key) && (depth < 2 || openDeep.has(key))
    out.push({ key, step, depth, hasKids: kids.length > 0 })
    if (isOpen) for (const k of kids) walk(k, depth + 1, key)
  }
  for (const r of props.roots) walk(r, 0, '')
  return out
})
const openDeep = reactive(new Set<string>())
function isOpen(r: Row) { return !closed.has(r.key) && (r.depth < 2 || openDeep.has(r.key)) }
function toggle(r: Row) {
  if (isOpen(r)) { closed.add(r.key); openDeep.delete(r.key) } else { closed.delete(r.key); openDeep.add(r.key) }
}

function status(s: Step): string | null {
  if (props.stale) return 'stale'
  const key = (s.notes ?? []).map(n => /^fact (.+)$/.exec(n)?.[1]).find(Boolean)
  if (key && props.projectKeys?.has(key)) return 'project_assumption'
  const basis = s.qualifiers?.basis
  if (basis === 'what_if') return 'what_if'
  if (basis === 'assumption' || basis === 'estimated') return 'assumption'
  return null
}
function quals(s: Step) {
  const q = { ...props.frame, ...(s.qualifiers ?? {}) }
  return [q.period, q.method, q.basis].filter(Boolean).join(' · ')
}
function basisText(s: Step) {
  return [s.kind !== 'calculated' ? s.kind : null, s.qualifiers?.basis && s.qualifiers.basis !== s.kind ? s.qualifiers.basis : null].filter(Boolean).join(' · ')
}
</script>

<template>
  <div class="table-wrap">
    <table class="data trace-table" data-testid="trace-tree">
      <colgroup><col class="c-step"><col class="c-val"><col class="c-formula"><col class="c-q"></colgroup>
      <thead><tr><th>Step</th><th class="num">Value</th><th>Formula or basis</th><th>Qualifiers</th></tr></thead>
      <tbody>
        <tr v-for="r in rows" :key="r.key">
          <td>
            <span class="step" :style="{ paddingLeft: `${r.depth * 20}px` }">
              <button v-if="r.hasKids" class="tog" :aria-expanded="isOpen(r)" :aria-label="isOpen(r) ? 'Collapse' : 'Expand'" @click="toggle(r)">
                <component :is="isOpen(r) ? ChevronDown : ChevronRight" /></button>
              <span v-else class="tog-space" />
              <span :class="{ strong: r.depth === 0 }">{{ r.step.label }}</span>
            </span>
          </td>
          <td class="num"><ValueCell :value="r.step.value" :unit="r.step.unit" :marker="`{{${traceId}::${r.step.id}}}`" from="trace explanation" :status="status(r.step)" /></td>
          <td class="formula-cell">
            <span v-if="r.step.formula" class="mono formula" :title="[r.step.formula, r.step.legal_ref].filter(Boolean).join(' · ')">{{ r.step.formula }}</span>
            <span v-else class="secondary">{{ basisText(r.step) }}</span>
            <span v-for="(e, i) in r.step.evidence ?? []" :key="i" class="src">
              <button class="btn link sm" @click="ev.open(`[${e.source}${e.locator ? `#${e.locator}` : ''}]`, 'trace explanation')">{{ basename(e.source) }}{{ e.locator ? ` · ${e.locator}` : '' }}</button>
              <StatusBadge v-if="e.status && e.status !== 'current'" :status="e.status" />
            </span>
          </td>
          <td class="secondary">{{ quals(r.step) }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.trace-table { table-layout: fixed; }
.c-step { width: 34%; } .c-val { width: 16.5%; } .c-formula { width: 31%; } .c-q { width: 18.5%; }
.step { display: flex; align-items: center; gap: 4px; }
.strong { font-weight: var(--font-weight-semibold); }
.tog { width: 20px; height: 20px; flex: none; display: grid; place-items: center; padding: 0; border: 0; background: none; color: var(--icon-default); border-radius: var(--radius-sm); cursor: pointer; }
.tog:hover { background: var(--bg-muted); }
.tog svg { width: 14px; height: 14px; }
.tog-space { width: 20px; flex: none; }
.formula-cell { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.formula-cell > * { vertical-align: middle; }
.formula { font-size: var(--font-size-xs); color: var(--text-secondary); }
.src { display: inline-flex; align-items: center; gap: 4px; margin-left: var(--space-2); }
.src .btn { height: auto; padding: 0; font-size: var(--font-size-xs); }
</style>
