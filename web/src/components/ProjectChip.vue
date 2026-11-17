<script setup lang="ts">
// Project name chip (plan 4.3); for memberships the origin and reason are in the tooltip.
import { computed } from 'vue'
import { Briefcase } from 'lucide-vue-next'
import { useProjects } from '@/composables/useScope'

const props = defineProps<{ id: string; origin?: string | null; reason?: string | null; link?: boolean }>()
const projects = useProjects()
const name = computed(() => projects.data.value?.find(p => p.id === props.id)?.name ?? props.id)
const tip = computed(() => [name.value, props.origin && `origin: ${props.origin}`, props.reason].filter(Boolean).join('\n'))
</script>

<template>
  <RouterLink v-if="link" class="chip" :to="{ name: 'project', params: { id }, query: { project: id } }" :title="tip">
    <Briefcase aria-hidden="true" />{{ name }}
    <span v-if="origin && origin !== 'rule'" class="tertiary">· {{ origin }}</span>
  </RouterLink>
  <span v-else class="chip" :title="tip"><Briefcase aria-hidden="true" />{{ name }}
    <span v-if="origin && origin !== 'rule'" class="tertiary">· {{ origin }}</span>
  </span>
</template>
