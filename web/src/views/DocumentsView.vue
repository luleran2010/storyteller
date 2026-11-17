<script setup lang="ts">
// Document catalog (plan 3.2): type, date, version, status with reason, main entity; filters; with a project
// selected, members only unless "show shared documents" is on (then members first, as the backend's boost mode).
import { docPath } from '@/router'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { get } from '@/api/client'
import type { Document, Member } from '@/api/types'
import { useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { basename, formatDate, humanize } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import EntityChip from '@/components/EntityChip.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.documents }])
const router = useRouter()
const { projectId } = useScope()
const type = ref('')
const status = ref('')
const entity = ref('')
const folder = ref('')
const search = ref('')
const shared = ref(false)

const all = useQuery({ queryKey: ['documents', {}], queryFn: () => get<Document[]>('/documents') })
const listQuery = computed(() => ({ type: type.value, status: status.value, entity: entity.value,
  project: projectId.value && !shared.value ? projectId.value : '' }))
const docs = useQuery({ queryKey: computed(() => ['documents', listQuery.value]), queryFn: () => get<Document[]>('/documents', listQuery.value) })
const members = useQuery({
  queryKey: computed(() => ['members', projectId.value, 'document']),
  enabled: computed(() => !!projectId.value),
  queryFn: () => get<Member[]>(`/projects/${projectId.value}/members`, { kind: 'document' }),
})
const memberOf = computed(() => new Map((members.data.value ?? []).filter(m => !['excluded', 'suggested'].includes(m.origin)).map(m => [m.object_id, m])))

const types = computed(() => [...new Set((all.data.value ?? []).map(d => d.doc_type))].sort())
const folders = computed(() => [...new Set((all.data.value ?? []).map(d => d.id.split('/')[0]))].sort())
const entities = computed(() => [...new Set((all.data.value ?? []).map(d => d.main_entity).filter(Boolean) as string[])].sort())

const rows = computed(() => {
  let r = (docs.data.value ?? []).filter(d => !folder.value || d.id.startsWith(folder.value + '/'))
  const s = search.value.trim().toLowerCase()
  if (s) r = r.filter(d => `${d.id} ${d.title ?? ''}`.toLowerCase().includes(s))
  if (projectId.value && shared.value) r = [...r].sort((a, b) => Number(memberOf.value.has(b.id)) - Number(memberOf.value.has(a.id)))
  return r
})
function open(d: Document) { router.push({ path: docPath(d.id) }) }
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1>{{ t.nav.documents }}</h1><div class="sub">Sources are read-only. Status shows whether a document is current, superseded or expired.</div></div>
    </div>
    <div class="toolbar">
      <input v-model="search" class="input" type="search" placeholder="Search title or path" aria-label="Search documents">
      <select v-model="type" class="select" aria-label="Type"><option value="">All types</option>
        <option v-for="x in types" :key="x" :value="x">{{ humanize(x) }}</option></select>
      <select v-model="status" class="select" aria-label="Status"><option value="">Any status</option>
        <option value="current">current</option><option value="superseded">superseded</option><option value="expired">expired</option></select>
      <select v-model="entity" class="select" aria-label="Entity"><option value="">Any entity</option>
        <option v-for="x in entities" :key="x" :value="x">{{ x }}</option></select>
      <select v-model="folder" class="select" aria-label="Folder"><option value="">All folders</option>
        <option v-for="x in folders" :key="x" :value="x">{{ x }}/</option></select>
      <label v-if="projectId" class="row toggle"><input v-model="shared" type="checkbox" data-testid="show-shared"> Show shared documents</label>
      <span class="caption">{{ rows.length }} documents</span>
    </div>
    <QueryState :loading="docs.isLoading.value" :error="docs.error.value" :empty="!rows.length" @retry="docs.refetch()">
      <div class="table-wrap">
        <table class="data" data-testid="doc-table">
          <thead><tr><th>Title</th><th>Type</th><th>Date</th><th>Version</th><th>Status</th><th>Entity</th><th v-if="projectId">Project</th></tr></thead>
          <tbody>
            <tr v-for="d in rows" :key="d.id" class="clickable" tabindex="0" :class="{ dim: projectId && shared && !memberOf.has(d.id) }" @click="open(d)" @keydown.enter="open(d)">
              <td><RouterLink :to="{ path: docPath(d.id) }" @click.stop>{{ d.title ?? basename(d.id) }}</RouterLink>
                <div class="caption mono">{{ d.id }}</div></td>
              <td class="caption">{{ humanize(d.doc_type) }}</td>
              <td class="caption">{{ formatDate(d.doc_date) }}</td>
              <td class="caption">{{ d.version ?? '—' }}</td>
              <td><StatusBadge :status="d.status" :title="d.status_reason ?? undefined" />
                <div v-if="d.status !== 'current' && d.status_reason" class="caption reason">{{ d.status_reason }}</div></td>
              <td><EntityChip v-if="d.main_entity" :id="d.main_entity" /></td>
              <td v-if="projectId">
                <ProjectChip v-if="memberOf.has(d.id)" :id="projectId" :origin="memberOf.get(d.id)!.origin" :reason="memberOf.get(d.id)!.reason" />
                <span v-else class="caption">shared</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>
  </div>
</template>

<style scoped>
.toggle { gap: var(--space-1); }
.reason { max-width: 260px; }
tr.dim td { opacity: 0.7; }
</style>
