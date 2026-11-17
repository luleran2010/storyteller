<script setup lang="ts">
// ST / ValueCell. A number on screen (plan 0 rule 1, 4.3) is a citation chip that opens its evidence; without a marker
// it is greyed out next to a dotted "untraced" tag. Formatting never adds digits the API did not send.
import { computed } from 'vue'
import { formatValue, fullValue } from '@/lib/format'
import { useEvidence } from '@/composables/useEvidence'

const props = defineProps<{ value: string | number | null | undefined; unit?: string | null; marker?: string | null; from?: string; status?: string | null; size?: 'lg' }>()
const ev = useEvidence()
const text = computed(() => formatValue(props.value, props.unit))
const title = computed(() => (props.value !== null && props.value !== undefined ? fullValue(props.value, props.unit) : undefined))
const LABEL: Record<string, string> = { what_if: 'what-if', project_assumption: 'project', assumption: 'assumption' }
const chipStatus = computed(() => {
  const s = props.status ?? 'current'
  return ['current', 'stale', 'what_if', 'project_assumption', 'assumption', 'superseded', 'expired', 'unverified'].includes(s) ? s : 'current'
})
</script>

<template>
  <button v-if="marker" type="button" class="cite vc" :class="[size, `st-${chipStatus}`]" :title="title" data-testid="value"
    @click.stop="ev.open(marker, from)">{{ text }}<span v-if="LABEL[chipStatus]" class="cite-label">· {{ LABEL[chipStatus] }}</span></button>
  <span v-else class="vc untraced" :class="size" :title="title">
    <span class="untraced-tag">untraced</span><span class="untraced-value">{{ text }}</span>
  </span>
</template>

<style scoped>
.vc { white-space: nowrap; }
.vc.lg { height: 28px; font-size: var(--font-size-xl); line-height: 26px; padding: 0 var(--space-2); }
.untraced { display: inline-flex; gap: 6px; align-items: center; color: var(--text-disabled); }
.untraced-tag {
  display: inline-flex; align-items: center; height: 16px; padding: 0 4px; font-size: var(--font-size-xs); line-height: 14px;
  color: var(--text-tertiary); border: 1px dotted var(--border-default); border-radius: var(--radius-sm);
}
.untraced-value { font-variant-numeric: tabular-nums; }
</style>
