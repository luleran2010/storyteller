<script setup lang="ts">
// A number on screen (plan 0 rule 1, 4.3): clickable back to its evidence; without a marker it is greyed out with an
// "untraced" badge. Formatting never adds digits the API did not send.
import { computed } from 'vue'
import { formatValue, fullValue } from '@/lib/format'
import { useEvidence } from '@/composables/useEvidence'
import StatusBadge from './StatusBadge.vue'

const props = defineProps<{ value: string | number | null | undefined; unit?: string | null; marker?: string | null; from?: string; status?: string | null; size?: 'lg' }>()
const ev = useEvidence()
const text = computed(() => formatValue(props.value, props.unit))
const title = computed(() => (props.value !== null && props.value !== undefined ? fullValue(props.value, props.unit) : undefined))
</script>

<template>
  <button v-if="marker" type="button" class="vc" :class="[size, status && `st-${status}`]" :title="title" data-testid="value"
    @click.stop="ev.open(marker, from)">{{ text }}</button>
  <span v-else class="vc untraced" :class="size" :title="title">{{ text }} <StatusBadge status="untraced" /></span>
</template>

<style scoped>
.vc { white-space: nowrap; font: inherit; font-weight: var(--font-weight-semibold); font-variant-numeric: tabular-nums; color: var(--text-link); background: none; border: 0; padding: 0; cursor: pointer; text-align: inherit; border-bottom: 1px dashed currentColor; }
.vc:hover { color: var(--action-primary-hover); }
.vc.lg { font-size: var(--font-size-xl); line-height: 1.27; }
.vc.st-stale { color: var(--status-warning-fg); }
.vc.st-what_if { color: var(--status-purple-fg); }
.untraced { color: var(--text-disabled); border: 0; cursor: default; display: inline-flex; gap: 4px; align-items: center; }
</style>
