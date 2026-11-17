<script setup lang="ts">
// Row actions (ST / Table / Cell "actions"): a more-2 IconButton that opens a small menu of links/actions.
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { MoreVertical } from 'lucide-vue-next'

defineProps<{ items: { label: string; run: () => void; disabled?: boolean; title?: string }[]; label?: string }>()
const open = ref(false)
const root = ref<HTMLElement>()
function onDoc(e: MouseEvent) { if (!root.value?.contains(e.target as Node)) open.value = false }
onMounted(() => document.addEventListener('mousedown', onDoc))
onBeforeUnmount(() => document.removeEventListener('mousedown', onDoc))
</script>

<template>
  <span ref="root" class="row-menu" @click.stop @keydown.esc="open = false">
    <button type="button" class="icon-btn" :aria-label="label ?? 'Actions'" :aria-expanded="open" @click="open = !open"><MoreVertical /></button>
    <span v-if="open" class="menu" role="menu">
      <button v-for="it in items" :key="it.label" type="button" role="menuitem" :disabled="it.disabled" :title="it.title"
        @click="open = false; it.run()">{{ it.label }}</button>
    </span>
  </span>
</template>

<style scoped>
.row-menu { position: relative; display: inline-flex; }
.menu {
  position: absolute; right: 0; top: 34px; z-index: 30; min-width: 180px; padding: var(--space-1); display: flex; flex-direction: column;
  background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-md); box-shadow: 0 4px 16px rgb(0 0 0 / 0.16);
}
.menu button { font: inherit; text-align: left; padding: 0 var(--space-2); height: 32px; color: var(--text-primary); background: none; border: 0; border-radius: var(--radius-sm); cursor: pointer; white-space: nowrap; }
.menu button:hover:not(:disabled) { background: var(--bg-muted); }
.menu button:disabled { color: var(--text-disabled); cursor: not-allowed; }
</style>
