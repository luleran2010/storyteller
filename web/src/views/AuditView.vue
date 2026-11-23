<script setup lang="ts">
// Audit log (plan 3.9): every override, approval, flag override, membership and assumption change, with who, when,
// what and why; filterable and exportable as CSV.
import { computed, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Download } from 'lucide-vue-next'
import { get, qs } from '@/api/client'
import type { User } from '@/api/types'
import { useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useUrlFilters } from '@/composables/useUrlFilters'
import { formatDate } from '@/lib/format'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'

interface Entry { id: number; at: string; actor: string; action: string; object_kind: string; object_id: string; project_id: string | null; details: Record<string, unknown> }

useCrumbs([{ label: 'Audit log' }])
const { projectId } = useScope()
const filters = useUrlFilters()
const actor = filters.text('actor')
const type = filters.text('type')
const from = filters.text('from')
const to = filters.text('to')
const users = useQuery({ queryKey: ['demo-users'], queryFn: () => get<User[]>('/auth/users'), staleTime: Infinity })
const query = computed(() => ({ actor: actor.value, type: type.value, project: projectId.value ?? '', from: from.value, to: to.value ? `${to.value}T23:59:59` : '' }))
const q = useQuery({ queryKey: computed(() => ['audit', query.value]), queryFn: () => get<Entry[]>('/audit', query.value) })
const TYPES = [['fact.', 'Fact overrides'], ['issue.', 'Issue resolutions'],
  ['calc.', 'Recomputes'], ['narrative.', 'Narratives'], ['project.', 'Project memberships'], ['claim.', 'Claims']]
function reason(e: Entry) { return String(e.details.reason ?? e.details.resolution ?? '') }
function extra(e: Entry) {
  const { reason: _r, resolution: _s, ...rest } = e.details
  return Object.entries(rest).map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ')
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1>Audit log</h1><div class="sub">Every human decision with who, when, what and why.</div></div>
      <a class="btn" :href="`/api/audit/export${qs(query)}`" download><Download class="ico" />Export CSV</a>
    </div>
    <div class="toolbar">
      <select v-model="type" class="select" aria-label="Type"><option value="">All actions</option>
        <option v-for="[v, l] in TYPES" :key="v" :value="v">{{ l }}</option></select>
      <select v-model="actor" class="select" aria-label="Actor"><option value="">Anyone</option>
        <option v-for="u in users.data.value ?? []" :key="u.id" :value="u.id">{{ u.name }}</option><option value="system">system</option></select>
      <label class="row">From <input v-model="from" class="input" type="date"></label>
      <label class="row">To <input v-model="to" class="input" type="date"></label>
      <span class="caption">{{ q.data.value?.length ?? 0 }} entries</span>
    </div>
    <QueryState :loading="q.isLoading.value" :error="q.error.value" :empty="!q.data.value?.length" empty-text="No audit entries match." @retry="q.refetch()">
      <div class="table-wrap">
        <table class="data" data-testid="audit-table">
          <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Object</th><th>Project</th><th>Why</th><th>Details</th></tr></thead>
          <tbody>
            <tr v-for="e in q.data.value" :key="e.id">
              <td class="caption nowrap">{{ formatDate(e.at, true) }}</td>
              <td>{{ users.data.value?.find(u => u.id === e.actor)?.name ?? e.actor }}</td>
              <td><code>{{ e.action }}</code></td>
              <td class="obj"><span class="caption">{{ e.object_kind }}</span> <span class="mono">{{ e.object_id }}</span></td>
              <td><ProjectChip v-if="e.project_id" :id="e.project_id" /></td>
              <td class="why">{{ reason(e) }}</td>
              <td class="caption details">{{ extra(e) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>
  </div>
</template>

<style scoped>
.ico { width: 16px; height: 16px; }
.nowrap { white-space: nowrap; }
.obj { max-width: 280px; word-break: break-all; }
.why { max-width: 320px; }
.details { max-width: 320px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
