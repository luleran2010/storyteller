<script setup lang="ts">
// ST / QualifierList (panel · tooltip): period, method, scope, basis, entity, project (plan 4.3). Changes between two
// frames ("v2 -> v3") are highlighted, because they are what sentence checks C1/C2 look at.
import { computed } from 'vue'
import { t } from '@/strings'

const props = withDefaults(defineProps<{ qualifiers?: Record<string, string> | null; projectLabel?: string; size?: 'panel' | 'tooltip' }>(), { size: 'panel' })
const ORDER = ['period', 'method', 'scope', 'basis', 'entity', 'project']
const rows = computed(() => {
  const q = props.qualifiers ?? {}
  const keys = [...ORDER.filter(k => k in q), ...Object.keys(q).filter(k => !ORDER.includes(k))]
  const out = keys.map(k => ({ k, label: t.qualifiers[k] ?? k, v: q[k], changed: String(q[k]).includes('->') }))
  if (!('project' in q)) out.push({ k: 'project', label: t.qualifiers.project, v: props.projectLabel ?? t.scope.company, changed: false })
  return out
})
</script>

<template>
  <dl class="quals" :class="`q-${size}`">
    <template v-for="r in rows" :key="r.k">
      <dt>{{ r.label }}</dt>
      <dd :class="{ changed: r.changed }">{{ r.v }}<span v-if="r.changed" class="sr-only"> (differs)</span></dd>
    </template>
  </dl>
</template>

<style scoped>
/* panel: rows 20 px, gap 6, key column 96 (12 tertiary), value 14 primary; tooltip: 16 px rows, gap 2, 12 px */
.quals { display: grid; grid-template-columns: 96px 1fr; gap: 6px var(--space-2); margin: 0; align-items: baseline; }
dt { font-size: var(--font-size-xs); color: var(--text-tertiary); }
dd { margin: 0; color: var(--text-primary); word-break: break-word; }
.q-tooltip { grid-template-columns: 64px 1fr; gap: 2px var(--space-2); }
.q-tooltip dd { font-size: var(--font-size-xs); }
.changed { background: var(--status-warning-bg); color: var(--status-warning-fg); border-radius: 2px; padding: 0 3px; font-weight: var(--font-weight-semibold); }
</style>
