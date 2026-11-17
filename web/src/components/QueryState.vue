<script setup lang="ts">
// Loading / error / empty states for a TanStack query. Errors are shown inline, never swallowed (plan 5).
import { t } from '@/strings'

defineProps<{ loading?: boolean; error?: unknown; empty?: boolean; emptyText?: string }>()
defineEmits<{ retry: [] }>()

function message(e: unknown): string {
  const err = e as { title?: string; message?: string }
  return err?.message || err?.title || String(e)
}
</script>

<template>
  <div v-if="loading" class="empty">{{ t.common.loading }}</div>
  <div v-else-if="error" class="empty error" role="alert">
    <div class="label">{{ t.common.error }}</div>
    <div class="caption">{{ message(error) }}</div>
    <button class="btn sm" style="margin-top: 8px" @click="$emit('retry')">{{ t.common.retry }}</button>
  </div>
  <div v-else-if="empty" class="empty">{{ emptyText ?? t.common.empty }}</div>
  <slot v-else />
</template>

<style scoped>
.error { color: var(--status-error-fg); }
</style>
