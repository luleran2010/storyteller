<script setup lang="ts">
// ST / ProjectChip: briefcase icon, project name and the membership origin ("· rule", "· derived", "· manual",
// "· suggested"; plan 4.3). The reason is in the tooltip. A suggested membership has a dotted border.
import { computed } from 'vue'
import { Briefcase } from 'lucide-vue-next'
import { useProjects } from '@/composables/useScope'

const props = defineProps<{ id: string; origin?: string | null; reason?: string | null; link?: boolean }>()
const projects = useProjects()
const name = computed(() => projects.data.value?.find(p => p.id === props.id)?.name ?? props.id)
const tip = computed(() => [name.value, props.origin && `origin: ${props.origin}`, props.reason].filter(Boolean).join('\n'))
</script>

<template>
  <RouterLink v-if="link" class="chip project" :class="{ suggested: origin === 'suggested' }"
    :to="{ name: 'project', params: { id }, query: { project: id } }" :title="tip">
    <Briefcase aria-hidden="true" />{{ name }}<span v-if="origin" class="origin">· {{ origin }}</span>
  </RouterLink>
  <span v-else class="chip project" :class="{ suggested: origin === 'suggested' }" :title="tip">
    <Briefcase aria-hidden="true" />{{ name }}<span v-if="origin" class="origin">· {{ origin }}</span>
  </span>
</template>
