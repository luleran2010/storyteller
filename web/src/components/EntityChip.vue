<script setup lang="ts">
// ST / EntityChip: stack icon + canonical entity id, name and aliases in the tooltip (plan 4.3).
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Layers } from 'lucide-vue-next'
import { get } from '@/api/client'

const props = defineProps<{ id: string }>()
const entities = useQuery({
  queryKey: ['entities'], staleTime: 300_000,
  queryFn: () => get<{ id: string; name: string; type: string; aliases: string[] }[]>('/entities'),
})
const e = computed(() => entities.data.value?.find(x => x.id === props.id))
const tip = computed(() => (e.value ? `${e.value.name} (${e.value.type})${e.value.aliases.length ? `\nAliases: ${e.value.aliases.join(', ')}` : ''}` : props.id))
</script>

<template>
  <span class="chip" :title="tip"><Layers aria-hidden="true" /><span class="chip-text">{{ id }}</span></span>
</template>
