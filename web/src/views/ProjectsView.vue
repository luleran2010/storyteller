<script setup lang="ts">
// Project list (plan 3.8): name, kind, period, status, members by kind, open issues, assumptions; filter by kind and status.
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useQueries } from '@tanstack/vue-query'
import { get } from '@/api/client'
import type { Issue, ProjectDetail } from '@/api/types'
import { useProjects } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { formatDate } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import QueryState from '@/components/QueryState.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.overview, to: { name: 'overview' } }, { label: t.nav.projects }])
const router = useRouter()
const projects = useProjects()
const kind = ref('')
const status = ref('active')
const rows = computed(() => (projects.data.value ?? []).filter(p => (!kind.value || p.kind === kind.value) && (!status.value || p.status === status.value)))
const kinds = computed(() => [...new Set((projects.data.value ?? []).map(p => p.kind).filter((k): k is string => !!k))].sort())
const details = useQueries({ queries: computed(() => rows.value.map(p => ({ queryKey: ['project', p.id], queryFn: () => get<ProjectDetail>(`/projects/${p.id}`) }))) })
const issues = useQueries({ queries: computed(() => rows.value.map(p => ({ queryKey: ['issues', { project: p.id, status: 'open' }], queryFn: () => get<Issue[]>('/issues', { project: p.id, status: 'open' }) }))) })
function counts(i: number) {
  const c = details.value[i]?.data?.counts ?? {}
  return Object.entries(c).map(([k, n]) => `${n} ${n === 1 ? k : k.endsWith('y') ? `${k.slice(0, -1)}ies` : `${k}s`}`).join(' · ')
}
function open(id: string) { router.push({ name: 'project', params: { id }, query: { project: id } }) }
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1>{{ t.nav.projects }}</h1><div class="sub">Tenders, customer engagements and reports. Projects organise work; they are not a security boundary.</div></div>
      <button class="btn primary" disabled title="Not available yet: project definitions live in the company profile (projects.yaml) and the API has no write path for them">New project</button>
    </div>
    <div class="toolbar">
      <select v-model="kind" class="select" aria-label="Kind"><option value="">All kinds</option><option v-for="k in kinds" :key="k" :value="k">{{ k.replace(/_/g, ' ') }}</option></select>
      <select v-model="status" class="select" aria-label="Status"><option value="active">Active</option><option value="archived">Archived</option><option value="">All</option></select>
    </div>
    <QueryState :loading="projects.isLoading.value" :error="projects.error.value" :empty="!rows.length" @retry="projects.refetch()">
      <div class="table-wrap">
        <table class="data" data-testid="project-table">
          <thead><tr><th>Project</th><th>Kind</th><th>Period</th><th>Status</th><th>Members</th><th class="num">Open issues</th><th class="num">Assumptions</th></tr></thead>
          <tbody>
            <tr v-for="(p, i) in rows" :key="p.id" class="clickable" tabindex="0" @click="open(p.id)" @keydown.enter="open(p.id)">
              <td><RouterLink :to="{ name: 'project', params: { id: p.id }, query: { project: p.id } }" @click.stop>{{ p.name }}</RouterLink><div class="caption mono">{{ p.id }}</div></td>
              <td class="caption kind">{{ p.kind?.replace(/_/g, ' ') }}</td>
              <td class="caption">{{ p.period_from ? `${formatDate(p.period_from)} – ${formatDate(p.period_to)}` : '—' }}</td>
              <td><StatusBadge :status="p.status" /></td>
              <td class="caption">{{ counts(i) }}</td>
              <td class="num">{{ issues[i]?.data?.length ?? '…' }}</td>
              <td class="num">{{ details[i]?.data?.assumptions.length ?? '…' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>
  </div>
</template>

<style scoped>
.kind { text-transform: capitalize; }
</style>
