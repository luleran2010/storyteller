<script setup lang="ts">
// ST / Banner (superseded · company-level · project-scope · stale; plus info, success and error for app messages):
// icon, message, optional action link on the right. 36 px for one line, padding 8 12, gap 8, radius 4.
import { computed } from 'vue'
import { Archive, Building2, Briefcase, History, Info, CheckCircle2, AlertCircle } from 'lucide-vue-next'

const props = defineProps<{
  type: 'superseded' | 'company-level' | 'project-scope' | 'stale' | 'info' | 'success' | 'error'
  action?: string
  actionDisabled?: boolean
}>()
const emit = defineEmits<{ action: [] }>()
const ICON = { superseded: Archive, 'company-level': Building2, 'project-scope': Briefcase, stale: History, info: Info, success: CheckCircle2, error: AlertCircle }
const icon = computed(() => ICON[props.type])
</script>

<template>
  <div class="st-banner" :class="`b-${type}`" :role="type === 'error' ? 'alert' : 'status'">
    <component :is="icon" class="b-ico" aria-hidden="true" />
    <div class="b-msg"><slot /></div>
    <button v-if="action" type="button" class="b-action" :disabled="actionDisabled" @click="emit('action')">{{ action }}</button>
    <slot name="action" />
  </div>
</template>

<style scoped>
.st-banner {
  display: flex; align-items: center; gap: var(--space-2); min-height: 36px; padding: var(--space-2) var(--space-3);
  border: 1px solid; border-radius: var(--radius-sm); color: var(--text-primary); margin-bottom: var(--space-3);
}
.b-ico { width: 16px; height: 16px; flex: none; align-self: flex-start; margin-top: 2px; }
.b-msg { flex: 1; min-width: 0; }
.b-action { flex: none; font: inherit; font-weight: var(--font-weight-semibold); color: var(--text-link); background: none; border: 0; padding: 0; cursor: pointer; align-self: flex-start; }
.b-action:hover:not(:disabled) { text-decoration: underline; }
.b-action:disabled { color: var(--text-disabled); cursor: default; }
.b-superseded { background: var(--status-neutral-bg); border-color: var(--status-neutral-border); }
.b-company-level { background: var(--bg-surface); border-color: var(--status-neutral-border); }
.b-project-scope, .b-info { background: var(--status-info-bg); border-color: var(--status-info-border); }
.b-project-scope .b-ico, .b-info .b-ico { color: var(--status-info-fg); }
.b-stale { background: var(--status-warning-bg); border-color: var(--status-warning-border); }
.b-stale .b-ico { color: var(--status-warning-fg); }
.b-success { background: var(--status-success-bg); border-color: var(--status-success-border); }
.b-success .b-ico { color: var(--status-success-fg); }
.b-error { background: var(--status-error-bg); border-color: var(--status-error-border); }
.b-error .b-ico { color: var(--status-error-fg); }
</style>
