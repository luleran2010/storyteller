<script setup lang="ts">
// Qualifiers of a value (plan 4.3): period, method, scope, basis, entity, project. Changes between two frames
// ("v2 -> v3") are highlighted, because they are what sentence checks C1/C2 look at.
import { computed } from 'vue'
import { t } from '@/strings'

const props = defineProps<{ qualifiers?: Record<string, string> | null; projectLabel?: string }>()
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
  <dl class="quals">
    <template v-for="r in rows" :key="r.k">
      <dt>{{ r.label }}</dt>
      <dd :class="{ changed: r.changed }">{{ r.v }}<span v-if="r.changed" class="sr-only"> (differs)</span></dd>
    </template>
  </dl>
</template>

<style scoped>
.quals { display: grid; grid-template-columns: 88px 1fr; gap: 2px var(--space-3); margin: 0; font-size: var(--font-size-xs); }
dt { color: var(--text-tertiary); }
dd { margin: 0; font-weight: var(--font-weight-semibold); word-break: break-word; }
dd.changed { color: var(--status-warning-fg); background: var(--status-warning-bg); border-left: 2px solid var(--status-warning-border); padding-left: 4px; }
</style>
