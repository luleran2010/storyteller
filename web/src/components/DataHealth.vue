<script setup lang="ts">
// Data health (plan 3.1): open issue counts per type, stale calculations, narratives with open flags or outdated,
// in the current project scope (or all projects); each count links to the filtered list. Used on the Overview for
// all projects and in a project's overview.
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { get } from '@/api/client'
import type { NarrativeRow, Overview } from '@/api/types'
import StatusBadge from './StatusBadge.vue'
import ProjectChip from './ProjectChip.vue'

const props = defineProps<{ projectId?: string | null }>()
const scope = computed(() => (props.projectId ? { project: props.projectId } : {}))
const q = useQuery({ queryKey: computed(() => ['overview', props.projectId ?? '']), queryFn: () => get<Overview>('/overview', scope.value) })
const narratives = useQuery({ queryKey: computed(() => ['narratives', props.projectId ?? '']), queryFn: () => get<NarrativeRow[]>('/narratives', scope.value) })

const HEALTH: [string, string][] = [['conflict', 'Open conflicts'], ['plausibility', 'Plausibility flags'], ['coverage', 'Coverage gaps'],
  ['missing_context', 'Missing context'], ['unsupported_claim', 'Unapproved claims in use']]
const flagged = computed(() => (narratives.data.value ?? []).filter(n => n.flags_open).length)
const outdated = computed(() => (narratives.data.value ?? []).filter(n => n.outdated).length)
</script>

<template>
  <section class="health-card" data-testid="data-health">
    <div class="head"><span class="card-title">Data health</span><ProjectChip v-if="projectId" :id="projectId" /><StatusBadge v-else status="company" label="all projects" /></div>
    <ul class="health">
      <li v-for="[k, label] in HEALTH" :key="k">
        <RouterLink :to="{ name: 'issues', query: { type: k, ...scope } }" :data-testid="`health-${k}`">
          <span class="count" :class="{ zero: !q.data.value?.open_issues[k] }">{{ q.data.value?.open_issues[k] ?? 0 }}</span>{{ label }}</RouterLink>
      </li>
      <li><RouterLink :to="{ name: 'calcs', query: { status: 'stale', ...scope } }" data-testid="health-stale">
        <span class="count" :class="{ zero: !q.data.value?.stale_traces }">{{ q.data.value?.stale_traces ?? 0 }}</span>Stale calculations</RouterLink></li>
      <li><RouterLink :to="{ name: 'narratives', query: { flags: 'open', ...scope } }" data-testid="health-flags"><span class="count" :class="{ zero: !flagged }">{{ flagged }}</span>Narratives with open sentence flags</RouterLink></li>
      <li><RouterLink :to="{ name: 'narratives', query: { status: 'outdated', ...scope } }" data-testid="health-outdated"><span class="count" :class="{ zero: !outdated }">{{ outdated }}</span>Approved narratives now outdated</RouterLink></li>
    </ul>
  </section>
</template>

<style scoped>
.health-card { background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); padding: 14px var(--space-4); }
.head { display: flex; align-items: center; gap: var(--space-3); margin-bottom: var(--space-3); }
.health { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.health a { display: flex; align-items: center; gap: var(--space-3); color: var(--text-primary); }
.count { min-width: 36px; text-align: right; font-size: var(--font-size-lg); font-weight: 700; color: var(--status-warning-fg); }
.count.zero { color: var(--text-tertiary); font-weight: 400; }
</style>
