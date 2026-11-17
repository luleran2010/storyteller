<script setup lang="ts">
// ST / ProjectChip: briefcase icon, project name and the membership origin ("· rule", "· derived", "· manual",
// "· suggested"; plan 4.3). The chip shows the short name (the part before ": ", e.g. "Tender T1" for
// "Tender T1: NordShip feeder newbuilding"); the full name and the reason are in the tooltip. A suggested
// membership has a dotted border.
import { computed } from 'vue'
import { Briefcase } from 'lucide-vue-next'
import { useProjects } from '@/composables/useScope'

const props = defineProps<{ id: string; origin?: string | null; reason?: string | null; link?: boolean }>()
const projects = useProjects()
const name = computed(() => projects.data.value?.find(p => p.id === props.id)?.name ?? props.id)
const short = computed(() => name.value.split(': ')[0].trim() || name.value)
const tip = computed(() => [name.value, props.origin && `origin: ${props.origin}`, props.reason].filter(Boolean).join('\n'))
const aria = computed(() => [name.value, props.origin].filter(Boolean).join(', '))
</script>

<template>
  <RouterLink v-if="link" class="chip project" :class="{ suggested: origin === 'suggested' }"
    :to="{ name: 'project', params: { id }, query: { project: id } }" :title="tip" :aria-label="aria">
    <Briefcase aria-hidden="true" /><span class="chip-text">{{ short }}</span><span v-if="origin" class="origin">· {{ origin }}</span>
  </RouterLink>
  <span v-else class="chip project" :class="{ suggested: origin === 'suggested' }" :title="tip" :aria-label="aria">
    <Briefcase aria-hidden="true" /><span class="chip-text">{{ short }}</span><span v-if="origin" class="origin">· {{ origin }}</span>
  </span>
</template>
