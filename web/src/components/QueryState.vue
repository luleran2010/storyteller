<script setup lang="ts">
// Loading / error / empty states for a TanStack query. Errors are shown inline, never swallowed (plan 5).
// An empty state says why the list is empty (`emptyText`), what to do about it (`emptyHint`) and may offer the next
// action (slot `empty-action`), so an empty page is never a dead end.
import { Inbox } from 'lucide-vue-next'
import { t } from '@/strings'

defineProps<{ loading?: boolean; error?: unknown; empty?: boolean; emptyText?: string; emptyHint?: string }>()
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
  <div v-else-if="empty" class="empty" :class="{ guided: emptyHint || $slots['empty-action'] }" data-testid="empty-state">
    <Inbox v-if="emptyHint || $slots['empty-action']" class="empty-ico" aria-hidden="true" />
    <div class="empty-text">{{ emptyText ?? t.common.empty }}</div>
    <div v-if="emptyHint" class="empty-hint">{{ emptyHint }}</div>
    <div v-if="$slots['empty-action']" class="empty-action"><slot name="empty-action" /></div>
  </div>
  <slot v-else />
</template>

<style scoped>
.error { color: var(--status-error-fg); }
.guided { display: flex; flex-direction: column; align-items: center; gap: var(--space-1); text-align: center; }
.empty-ico { width: 24px; height: 24px; color: var(--icon-default); margin-bottom: var(--space-1); }
.guided .empty-text { color: var(--text-primary); font-weight: var(--font-weight-semibold); }
.empty-hint { max-width: 520px; color: var(--text-secondary); }
.empty-action { margin-top: var(--space-2); display: flex; gap: var(--space-2); flex-wrap: wrap; justify-content: center; }
</style>
