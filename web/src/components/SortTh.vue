<script setup lang="ts">
// ST / Table / HeaderCell with the arrow-up-down sort icon; click toggles the sort of its column.
import { ArrowUpDown, ArrowUp, ArrowDown } from 'lucide-vue-next'

const props = defineProps<{ col: string; sort: { col: string; dir: 1 | -1 } | null; align?: 'left' | 'right' }>()
const emit = defineEmits<{ sort: [{ col: string; dir: 1 | -1 } | null] }>()
function toggle() {
  const s = props.sort
  emit('sort', s?.col !== props.col ? { col: props.col, dir: 1 } : s.dir === 1 ? { col: props.col, dir: -1 } : null)
}
</script>

<template>
  <th :class="{ num: align === 'right' }" :aria-sort="sort?.col === col ? (sort.dir === 1 ? 'ascending' : 'descending') : 'none'">
    <button type="button" class="th-sort" @click="toggle"><slot />
      <component :is="sort?.col !== col ? ArrowUpDown : sort.dir === 1 ? ArrowUp : ArrowDown" class="sort" aria-hidden="true" /></button>
  </th>
</template>

<style scoped>
.th-sort { display: inline-flex; align-items: center; gap: 4px; font: inherit; color: inherit; background: none; border: 0; padding: 0; cursor: pointer; }
.th-sort .sort { margin-left: 0; }
</style>
