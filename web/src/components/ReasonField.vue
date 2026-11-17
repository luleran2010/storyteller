<script setup lang="ts">
// ST / ReasonField (default · filled · error): label "… (required)" 12 semibold, 72 px text area, error message with
// an icon. Every human action needs a reason that is written to the audit log (plan 0 rule 3).
import { ref } from 'vue'
import { AlertCircle } from 'lucide-vue-next'

withDefaults(defineProps<{
  label?: string
  placeholder?: string
  error?: string
  optional?: boolean
  testid?: string
  rows?: number
  disabled?: boolean
}>(), { label: 'Reason', placeholder: 'Why is this correct? The reason is stored in the audit log.', rows: 3 })
const model = defineModel<string>({ default: '' })
const area = ref<HTMLTextAreaElement>()
defineExpose({ focus: () => area.value?.focus() })
</script>

<template>
  <label class="reason">
    <span class="r-label">{{ label }}{{ optional ? '' : ' (required)' }}</span>
    <textarea ref="area" v-model="model" class="textarea" :class="{ invalid: !!error }" :rows="rows" :placeholder="placeholder"
      :disabled="disabled" :aria-invalid="!!error" :data-testid="testid" />
    <span v-if="error" class="r-error" role="alert"><AlertCircle aria-hidden="true" />{{ error }}</span>
  </label>
</template>

<style scoped>
.reason { display: flex; flex-direction: column; gap: var(--space-1); width: 100%; }
.r-label { font-size: var(--font-size-xs); line-height: 1.33; font-weight: var(--font-weight-semibold); color: var(--text-secondary); }
.textarea { min-height: 72px; }
.textarea.invalid { border: 2px solid var(--status-error-fg); }
.r-error { display: flex; align-items: center; gap: 4px; font-size: var(--font-size-xs); line-height: 1.33; color: var(--status-error-fg); }
.r-error svg { width: 14px; height: 14px; }
</style>
