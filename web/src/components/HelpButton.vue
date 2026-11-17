<script setup lang="ts">
// Help icon button at the right end of the top bar (ST / TopBar, IconButton with question-line).
// The API has no help content, so the popover explains the reading rules of the screens (plan 0 hard rules).
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { CircleHelp } from 'lucide-vue-next'

const open = ref(false)
const root = ref<HTMLElement>()
function onDoc(e: MouseEvent) { if (!root.value?.contains(e.target as Node)) open.value = false }
onMounted(() => document.addEventListener('mousedown', onDoc))
onBeforeUnmount(() => document.removeEventListener('mousedown', onDoc))
</script>

<template>
  <div ref="root" class="help" @keydown.escape="open = false">
    <button type="button" class="icon-btn" :class="{ on: open }" aria-label="Help" title="Help" :aria-expanded="open"
      data-testid="help" @click="open = !open"><CircleHelp aria-hidden="true" /></button>
    <div v-if="open" class="pop" role="dialog" aria-label="Help">
      <div class="label">Reading Storyteller</div>
      <ul>
        <li>Every number is a chip: click it to see where it comes from. Grey numbers are not verified against a source.</li>
        <li>Status is shown with an icon and a word (current, superseded, stale, what-if, project assumption), never by colour alone.</li>
        <li>A dotted underline with a flag marks a sentence that failed a consistency check; hover the flag for the reason.</li>
        <li>The project switcher sets the scope of every list. Project figures are kept apart from company-level figures.</li>
        <li>Every decision (override, approval, member change) needs a reason and is written to the audit log.</li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.help { position: relative; flex: none; }
.pop {
  position: absolute; top: 40px; right: 0; z-index: 60; width: 340px; padding: var(--space-4);
  background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-md); box-shadow: 0 4px 16px rgb(0 0 0 / 0.16);
}
ul { margin: var(--space-2) 0 0; padding-left: var(--space-4); color: var(--text-secondary); display: flex; flex-direction: column; gap: var(--space-2); }
</style>
