<script setup lang="ts">
// Why a calculation is stale: each input that resolves differently now, with the value the trace used, the value now
// and what differs (in words, not colour). For a project summary each row also says how many traces use it.
import { ArrowRight } from 'lucide-vue-next'
import type { ChangedInput, StaleChange } from '@/api/types'
import { basename, formatValue } from '@/lib/format'

defineProps<{ changes: (ChangedInput | StaleChange)[]; summary?: boolean }>()

const WHAT: Record<string, string> = {
  value: 'value changed', precision: 'same number, stored with other decimals', unit: 'unit changed',
  project: 'project assumption added or removed', sources: 'sources changed', added: 'now has a value',
  removed: 'no value any more', changed: 'changed',
}
type V = { value: string; unit?: string | null; project?: string | null; sources: string[] } | null | undefined
const show = (v: V) => (v ? formatValue(v.value, v.unit) : '')
const where = (v: V) => (v ? [v.project ? `project ${v.project}` : 'company level', ...v.sources.map(basename)].join(' · ') : '')
function note(c: ChangedInput | StaleChange, summary: boolean): string {
  if (c.what === 'added') return 'An optional input that had no value has one now: recomputing may use it.'
  if (c.what === 'removed') return 'It has no value any more: recomputing may leave it out or fail.'
  const parts: string[] = []
  if (!('before_recorded' in c) ? !c.before : !c.before_recorded) parts.push('The value used was not recorded (computed before calculations kept their input values).')
  if (summary) {
    const s = c as StaleChange
    parts.push(`${s.traces} stale trace${s.traces === 1 ? '' : 's'} use${s.traces === 1 ? 's' : ''} it` +
      (s.used < s.traces ? `; in ${s.traces - s.used} of them no step uses it, so recomputing should give the same figures.` : '.'))
  } else if (!(c as ChangedInput).used) {
    parts.push('No step of this result uses it (it was read but not needed), so recomputing should give the same figures.')
  }
  return parts.join(' ')
}
</script>

<template>
  <ul class="changes" data-testid="changed-inputs">
    <li v-for="c in changes" :key="c.fact_key + JSON.stringify(c.now)" class="change" data-testid="changed-input">
      <div class="head"><span class="label">{{ c.label }}</span><span class="what">{{ WHAT[c.what] ?? c.what }}</span></div>
      <div class="values">
        <span class="was" :title="where(c.before)">{{ c.before ? show(c.before) : c.what === 'added' ? 'no value' : 'not recorded' }}</span>
        <ArrowRight class="arrow" aria-label="now" />
        <span class="now" :title="where(c.now)">{{ c.now ? show(c.now) : 'no value' }}</span>
        <span class="caption">{{ where(c.now) || where(c.before) }}</span>
      </div>
      <div v-if="note(c, !!summary)" class="caption">{{ note(c, !!summary) }}</div>
    </li>
  </ul>
</template>

<style scoped>
.changes { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.change { display: flex; flex-direction: column; gap: 2px; }
.head { display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: baseline; }
.label { font-weight: var(--font-weight-semibold); }
.what { font-size: var(--font-size-xs); color: var(--text-secondary); }
.values { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-variant-numeric: tabular-nums; }
.was { text-decoration: line-through; color: var(--text-secondary); }
.now { font-weight: var(--font-weight-semibold); }
.arrow { width: 14px; height: 14px; color: var(--icon-default); }
</style>
