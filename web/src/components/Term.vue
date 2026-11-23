<script setup lang="ts">
// A glossary term in running text: dotted underline, and the definition (lib/guide.ts GLOSSARY) on hover or focus.
// <Term name="stale" /> shows the term itself; <Term name="what-if">what-if runs</Term> shows the slot text.
// The tooltip is teleported to the body with fixed coordinates, so title rows that clip their overflow do not cut it.
import { computed, ref } from 'vue'
import { GLOSSARY } from '@/lib/guide'

const props = defineProps<{ name: string }>()
const text = computed(() => GLOSSARY[props.name] ?? '')
const el = ref<HTMLElement>()
const pos = ref<{ left: string; top: string } | null>(null)
const id = `term-${Math.random().toString(36).slice(2, 8)}`
function show() {
  const r = el.value?.getBoundingClientRect()
  if (!r) return
  pos.value = { left: `${Math.max(8, Math.min(r.left, window.innerWidth - 316))}px`, top: `${r.bottom + 6}px` }
}
function hide() { pos.value = null }
</script>

<template>
  <span ref="el" class="term" tabindex="0" :aria-describedby="text ? id : undefined"
    @mouseenter="show" @mouseleave="hide" @focus="show" @blur="hide" @keydown.escape="hide"><slot>{{ name }}</slot></span>
  <Teleport v-if="text" to="body">
    <span v-show="pos" :id="id" class="term-tip" role="tooltip" :style="pos ?? undefined">{{ text }}</span>
  </Teleport>
</template>

<style scoped>
.term { text-decoration: underline dotted var(--text-tertiary); text-underline-offset: 3px; cursor: help; }
.term:focus-visible { outline-offset: 2px; }
.term-tip {
  position: fixed; z-index: 170; width: max-content; max-width: 300px; padding: var(--space-2) var(--space-3); pointer-events: none;
  font-size: var(--font-size-xs); font-weight: 400; line-height: 1.4; white-space: normal; text-align: left;
  color: var(--text-primary); background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-sm);
  box-shadow: 0 4px 16px rgb(0 0 0 / 0.16);
}
</style>
