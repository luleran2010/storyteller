<script setup lang="ts">
// Narrative workflow steps (S5b–S6e): numbered 24 px markers joined by 40 px connectors; done steps show a check.
// Request · Content plan · Draft · Review and approve · Export.
import { CheckCircle2 } from 'lucide-vue-next'

defineProps<{ current: number }>()   // 1-based index of the current step; lower steps are done
const STEPS = ['Request', 'Content plan', 'Draft', 'Review and approve', 'Export']
</script>

<template>
  <ol class="wf" aria-label="Workflow">
    <template v-for="(s, i) in STEPS" :key="s">
      <li v-if="i > 0" class="connector" :class="{ done: i < current }" aria-hidden="true" />
      <li class="step" :class="{ done: i + 1 < current, current: i + 1 === current }" :aria-current="i + 1 === current ? 'step' : undefined">
        <span class="marker"><CheckCircle2 v-if="i + 1 < current" aria-hidden="true" /><template v-else>{{ i + 1 }}</template></span>
        <span class="name">{{ s }}<span v-if="i + 1 < current" class="sr-only"> (done)</span></span>
      </li>
    </template>
  </ol>
</template>

<style scoped>
.wf { list-style: none; display: flex; align-items: center; gap: var(--space-2); padding: 0; margin: 0 0 var(--space-3); flex-wrap: wrap; }
.step { display: flex; align-items: center; gap: var(--space-2); color: var(--text-secondary); }
.marker {
  width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; flex: none;
  font-size: var(--font-size-xs); font-weight: var(--font-weight-semibold); color: var(--text-secondary);
  background: var(--bg-surface); border: 1px solid var(--border-default);
}
.marker svg { width: 14px; height: 14px; }
.step.done .marker { background: var(--status-success-bg); border-color: var(--status-success-border); color: var(--status-success-fg); }
.step.current .marker { background: var(--action-primary); border-color: var(--action-primary); color: var(--text-on-action); }
.step.current .name { color: var(--text-primary); font-weight: var(--font-weight-semibold); }
.connector { width: 40px; height: 2px; background: var(--border-subtle); }
.connector.done { background: var(--status-success-border); }
</style>
