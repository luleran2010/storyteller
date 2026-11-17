<script setup lang="ts">
// ST / Scrim + ST / Dialog: 560 px (or wider), radius 8, shadow 0 12 32 / 24 %; header (title 18 semibold + close
// IconButton, padding 16 20), body (padding 4 20), footer (padding 16 20, buttons right-aligned).
import { onMounted, ref } from 'vue'
import { X } from 'lucide-vue-next'

withDefaults(defineProps<{ title: string; width?: number; testid?: string; form?: boolean }>(), { width: 560, form: true })
const emit = defineEmits<{ close: []; submit: [] }>()
const root = ref<HTMLElement>()
onMounted(() => root.value?.querySelector<HTMLElement>('textarea, input, select, [autofocus]')?.focus())
</script>

<template>
  <Teleport to="body">
    <div class="st-scrim" @click.self="emit('close')" @keydown.esc="emit('close')">
      <component :is="form ? 'form' : 'div'" ref="root" class="st-dialog" role="dialog" aria-modal="true" :aria-label="title"
        :data-testid="testid" :style="{ width: `min(${width}px, 94vw)` }" @submit.prevent="emit('submit')">
        <div class="d-header">
          <h2 class="d-title">{{ title }}</h2>
          <button type="button" class="icon-btn" aria-label="Close" @click="emit('close')"><X /></button>
        </div>
        <div class="d-body"><slot /></div>
        <div class="d-footer"><slot name="footer" /></div>
      </component>
    </div>
  </Teleport>
</template>

<style scoped>
.st-scrim { position: fixed; inset: 0; z-index: 150; display: grid; place-items: center; background: rgb(26 26 26 / 0.48); }
.st-dialog {
  display: flex; flex-direction: column; max-height: 90vh; background: var(--bg-surface); color: var(--text-primary);
  border: 1px solid var(--border-default); border-radius: var(--radius-md); box-shadow: 0 12px 32px rgb(0 0 0 / 0.24);
}
.d-header { display: flex; align-items: center; gap: var(--space-2); padding: var(--space-4) 20px; }
.d-title { flex: 1; font-size: var(--font-size-lg); line-height: 1.33; }
.d-body { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-1) 20px; overflow: auto; color: var(--text-secondary); }
.d-footer { display: flex; align-items: center; justify-content: flex-end; gap: var(--space-2); padding: var(--space-4) 20px; }
</style>
