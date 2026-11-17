<script setup lang="ts">
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-vue-next'
import { useUi } from '@/stores/ui'

const ui = useUi()
const icons = { error: AlertCircle, success: CheckCircle2, info: Info }
</script>

<template>
  <div class="toasts" role="status" aria-live="polite">
    <div v-for="m in ui.toasts" :key="m.id" class="toast" :class="`tone-${m.kind === 'error' ? 'error' : m.kind === 'success' ? 'success' : 'info'}`">
      <component :is="icons[m.kind]" class="ico" aria-hidden="true" />
      <div class="body">
        <div class="label">{{ m.title }}</div>
        <div v-if="m.detail" class="detail">{{ m.detail }}</div>
      </div>
      <button class="btn link" :aria-label="'Dismiss'" @click="ui.dismiss(m.id)"><X class="ico" /></button>
    </div>
  </div>
</template>

<style scoped>
.toasts { position: fixed; right: var(--space-4); bottom: var(--space-4); z-index: 100; display: flex; flex-direction: column; gap: var(--space-2); width: 380px; }
.toast { display: flex; gap: var(--space-2); align-items: flex-start; padding: var(--space-3); border: 1px solid; border-radius: var(--radius-md); box-shadow: 0 6px 20px rgb(0 0 0 / 0.15); }
.ico { width: 16px; height: 16px; flex: none; margin-top: 2px; }
.body { flex: 1; min-width: 0; }
.detail { font-size: var(--font-size-xs); word-break: break-word; }
</style>
