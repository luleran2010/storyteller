<script setup lang="ts">
// Document catalog (plan 3.2, S1a/S1c): title row with count and Upload, project-scope banner, ST / FilterBar,
// table Title · Type · Date · Version · Status · Entities · Projects · actions. With a project selected, members
// only unless "Show shared documents" is on (then members first, as the backend's boost mode).
import { docPath } from '@/router'
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQueries, useQuery } from '@tanstack/vue-query'
import { Search, X } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { Document, Member } from '@/api/types'
import { useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useUrlFilters } from '@/composables/useUrlFilters'
import { basename, formatDate, humanize } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import EntityChip from '@/components/EntityChip.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import Banner from '@/components/Banner.vue'
import RowMenu from '@/components/RowMenu.vue'
import SortTh from '@/components/SortTh.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.documents }, { label: 'Catalog' }])
const route = useRoute()
const router = useRouter()
const { projectId, project, projects, setProject } = useScope()
const filters = useUrlFilters()
const type = filters.text('type')
const status = filters.text('status')
const entity = filters.text('entity')
const search = filters.text('q')
const shared = filters.flag('shared')
const sort = ref<{ col: string; dir: 1 | -1 } | null>(null)

const all = useQuery({ queryKey: ['documents', {}], queryFn: () => get<Document[]>('/documents') })
const listQuery = computed(() => ({ type: type.value, status: status.value, entity: entity.value,
  project: projectId.value && !shared.value ? projectId.value : '' }))
const docs = useQuery({ queryKey: computed(() => ['documents', listQuery.value]), queryFn: () => get<Document[]>('/documents', listQuery.value) })

// Projects column: memberships of every active project (the document list carries none; derived from the
// existing members endpoint, one request per project, cached)
const activeProjects = computed(() => (projects.data.value ?? []).filter(p => p.status !== 'archived'))
const memberQueries = useQueries({
  queries: computed(() => activeProjects.value.map(p => ({
    queryKey: ['members', p.id, 'document'],
    queryFn: () => get<Member[]>(`/projects/${p.id}/members`, { kind: 'document' }),
    staleTime: 60_000,
  }))),
})
const membershipsOf = computed(() => {
  const map = new Map<string, Member[]>()
  for (const q of memberQueries.value) {
    for (const m of (q.data as Member[] | undefined) ?? []) {
      if (['excluded', 'suggested'].includes(m.origin)) continue
      map.set(m.object_id, [...(map.get(m.object_id) ?? []), m])
    }
  }
  return map
})
const memberOf = computed(() => new Map((membershipsOf.value.size ? [...membershipsOf.value] : [])
  .map(([id, ms]) => [id, ms.find(m => m.project_id === projectId.value)] as const).filter(([, m]) => !!m) as [string, Member][]))

const types = computed(() => [...new Set((all.data.value ?? []).map(d => d.doc_type))].sort())
const entities = computed(() => [...new Set((all.data.value ?? []).map(d => d.main_entity).filter(Boolean) as string[])].sort())

const rows = computed(() => {
  let r = docs.data.value ?? []
  const s = search.value.trim().toLowerCase()
  // search covers the title, the path (folder) and the entity
  if (s) r = r.filter(d => `${d.id} ${d.title ?? ''} ${d.main_entity ?? ''}`.toLowerCase().includes(s))
  if (projectId.value && shared.value) r = [...r].sort((a, b) => Number(memberOf.value.has(b.id)) - Number(memberOf.value.has(a.id)))
  if (sort.value) {
    const { col, dir } = sort.value
    const key = (d: Document) => String(col === 'title' ? (d.title ?? basename(d.id)) : (d as Record<string, unknown>)[col] ?? '')
    r = [...r].sort((a, b) => key(a).localeCompare(key(b)) * dir)
  }
  return r
})
const total = computed(() => all.data.value?.length ?? 0)
const countLine = computed(() => projectId.value && !shared.value
  ? `${rows.value.length} documents in ${project.value?.name ?? projectId.value}`
  : `${rows.value.length} of ${total.value} documents`)
function open(d: Document) { router.push({ path: docPath(d.id) }) }
function ask(d: Document) { router.push({ name: 'chat', query: { focus: `document:${d.id}`, ...(projectId.value ? { project: projectId.value } : {}) } }) }
function pickProject(e: Event) { const v = (e.target as HTMLSelectElement).value; setProject(v || null) }
</script>

<template>
  <div class="page">
    <div class="title-row">
      <h1>{{ t.nav.documents }}</h1>
      <span class="count" data-testid="doc-count">{{ countLine }}</span>
      <div class="actions">
        <button class="btn primary" disabled title="Not available yet: the API has no upload endpoint">
          {{ projectId ? `Upload to ${project?.name ?? projectId}` : 'Upload' }}</button>
      </div>
    </div>

    <Banner v-if="projectId" type="project-scope">
      Project scope: {{ project?.name ?? projectId }} · only project members are listed; shared documents are hidden.
    </Banner>

    <div class="filterbar">
      <label class="fb-search"><Search aria-hidden="true" />
        <input v-model="search" type="search" placeholder="Search title or entity" aria-label="Search documents"></label>
      <select v-model="type" class="fb-select" :class="{ set: type }" aria-label="Type"><option value="">Type</option>
        <option v-for="x in types" :key="x" :value="x">{{ humanize(x) }}</option></select>
      <select v-model="status" class="fb-select" :class="{ set: status }" aria-label="Status"><option value="">Status</option>
        <option value="current">current</option><option value="superseded">superseded</option><option value="expired">expired</option></select>
      <select v-model="entity" class="fb-select" :class="{ set: entity }" aria-label="Entity"><option value="">Entity</option>
        <option v-for="x in entities" :key="x" :value="x">{{ x }}</option></select>
      <button v-if="projectId" type="button" class="fb-chip" data-testid="clear-project" :title="'Show all projects'" @click="setProject(null)">
        Project: {{ project?.name ?? projectId }}<X aria-hidden="true" /></button>
      <select v-else class="fb-select" aria-label="Project" value="" @change="pickProject">
        <option value="">Project: All</option>
        <option v-for="p in activeProjects" :key="p.id" :value="p.id">Project: {{ p.name }}</option>
      </select>
      <span class="spacer" />
      <label v-if="projectId" class="fb-toggle"><input v-model="shared" type="checkbox" data-testid="show-shared">Show shared documents</label>
    </div>

    <QueryState :loading="docs.isLoading.value" :error="docs.error.value" :empty="!rows.length" @retry="docs.refetch()"
      :empty-text="type || status || entity || search.trim() ? 'No document matches these filters.' : projectId ? 'No documents belong to this project yet.' : 'The corpus has no documents yet.'"
      :empty-hint="type || status || entity || search.trim() ? 'Clear a filter or change the search.'
        : projectId ? 'Turn on “Show shared documents”, or add a document to the project from the document’s page.'
        : 'An administrator builds the catalog on the server with “storyteller ingest”.'">
      <div class="table-wrap">
        <table class="data" data-testid="doc-table">
          <colgroup><col class="c-title"><col class="c-type"><col class="c-date"><col class="c-ver"><col class="c-status"><col class="c-ent"><col class="c-proj"><col class="c-act"></colgroup>
          <thead><tr>
            <SortTh col="title" :sort="sort" @sort="s => sort = s">Title</SortTh>
            <SortTh col="doc_type" :sort="sort" @sort="s => sort = s">Type</SortTh>
            <SortTh col="doc_date" :sort="sort" @sort="s => sort = s">Date</SortTh>
            <SortTh col="version" :sort="sort" @sort="s => sort = s">Version</SortTh>
            <SortTh col="status" :sort="sort" @sort="s => sort = s">Status</SortTh>
            <th>Entities</th><th>Projects</th><th class="actions"><span class="sr-only">Actions</span></th>
          </tr></thead>
          <tbody>
            <tr v-for="d in rows" :key="d.id" class="clickable" tabindex="0" :data-doc="d.id"
              :class="{ dim: projectId && shared && !memberOf.has(d.id) }" @click="open(d)" @keydown.enter="open(d)">
              <td class="title-cell"><RouterLink :to="{ path: docPath(d.id) }" :title="d.id" @click.stop>{{ d.title ?? basename(d.id) }}</RouterLink></td>
              <td class="secondary">{{ humanize(d.doc_type) }}</td>
              <td class="secondary">{{ formatDate(d.doc_date) }}</td>
              <td class="secondary">{{ d.version ?? '—' }}</td>
              <td><StatusBadge :status="d.status" :title="d.status_reason ?? undefined" /></td>
              <td><EntityChip v-if="d.main_entity" :id="d.main_entity" /><span v-else class="secondary">—</span></td>
              <td>
                <!-- in a project scope only that project's membership; under All projects every membership -->
                <span v-if="projectId && memberOf.has(d.id)" class="chips">
                  <ProjectChip :id="projectId" :origin="memberOf.get(d.id)!.origin" :reason="memberOf.get(d.id)!.reason" />
                </span>
                <span v-else-if="!projectId && membershipsOf.get(d.id)?.length" class="chips">
                  <ProjectChip v-for="m in membershipsOf.get(d.id)" :key="m.project_id" :id="m.project_id" :origin="m.origin" :reason="m.reason" />
                </span>
                <span v-else class="secondary">{{ projectId && shared ? 'shared' : '—' }}</span>
              </td>
              <td class="actions"><RowMenu :label="`Actions for ${d.title ?? basename(d.id)}`"
                :items="[{ label: 'Open document', run: () => open(d) }, { label: 'Ask in chat', run: () => ask(d) }]" /></td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>
  </div>
</template>

<style scoped>
table.data { table-layout: fixed; }
.c-title { width: 234px; } .c-type { width: 150px; } .c-date { width: 110px; } .c-ver { width: 80px; }
.c-status { width: 130px; } .c-ent { width: 170px; } .c-proj { width: auto; } .c-act { width: 48px; }
.title-cell a { color: var(--text-primary); display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.title-cell a:hover { color: var(--text-link); }
td { overflow: hidden; text-overflow: ellipsis; }
.chips { display: flex; gap: 4px; flex-wrap: wrap; }
tr.dim td { opacity: 0.7; }
</style>
