<script setup lang="ts">
import { X } from 'lucide-vue-next'
import { useEvidence } from '@/composables/useEvidence'

defineProps<{ marker: string }>()
const { close } = useEvidence()
</script>

<template>
  <aside class="ev panel" aria-label="Evidence">
    <div class="row"><span class="mono">{{ marker }}</span><span class="spacer" />
      <button class="btn link icon" aria-label="Close" @click="close"><X /></button></div>
  </aside>
</template>

<style scoped>
.ev { border-radius: 0; border-width: 0 0 0 1px; padding: var(--space-4); overflow: auto; }
</style>
