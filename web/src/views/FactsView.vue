<script setup lang="ts">
// Facts (plan 5.4), laid out like the document catalog: title row with count, project-scope banner, ST / FilterBar,
// table Fact · Value · Entity · Basis · Source · Status · Projects · actions. One row per fact key with the value in
// use; with a project selected, the project's facts with its project assumptions in place of the company values. A
// value is a citation chip that opens its evidence: the sources, and the values that lost with the reason.
import { docPath } from '@/router'
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { Search, X } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { Document, FactRow } from '@/api/types'
import { useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useEvidence } from '@/composables/useEvidence'
import { basename, humanize } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import EntityChip from '@/components/EntityChip.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import ValueCell from '@/components/ValueCell.vue'
import QueryState from '@/components/QueryState.vue'
import Banner from '@/components/Banner.vue'
import RowMenu from '@/components/RowMenu.vue'
import SortTh from '@/components/SortTh.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.facts }, { label: 'All facts' }])
const route = useRoute()
const router = useRouter()
const ev = useEvidence()
const { projectId, project, projects, setProject } = useScope()
const str = (v: unknown) => (typeof v === 'string' ? v : '')
const category = ref(str(route.query.category))
const entity = ref(str(route.query.entity))
const basis = ref('')
const status = ref('')
const search = ref('')
const sort = ref<{ col: string; dir: 1 | -1 } | null>(null)

const facts = useQuery({
  queryKey: computed(() => ['facts', { project: projectId.value ?? '' }]),
  queryFn: () => get<FactRow[]>('/facts', projectId.value ? { project: projectId.value } : {}),
})
// document titles for the Source column (the catalog's cached list)
const docs = useQuery({ queryKey: ['documents', {}], queryFn: () => get<Document[]>('/documents'), staleTime: 60_000 })
const docTitle = computed(() => new Map((docs.data.value ?? []).map(d => [d.id, d.title ?? basename(d.id)])))
const activeProjects = computed(() => (projects.data.value ?? []).filter(p => p.status !== 'archived'))

const all = computed(() => facts.data.value ?? [])
const options = (pick: (f: FactRow) => string | null | undefined) => [...new Set(all.value.map(pick).filter(Boolean) as string[])].sort()
const categories = computed(() => options(f => f.category))
const entities = computed(() => options(f => (category.value && f.category !== category.value ? null : f.entity_id)))
const bases = computed(() => options(f => basisOf(f)))
const STATUSES: Record<string, { label: string; test: (f: FactRow) => boolean }> = {
  conflict: { label: 'sources disagree', test: f => f.conflicts > 0 },
  issue: { label: 'open data issue', test: f => f.issues.length > 0 },
  project_assumption: { label: 'project assumption', test: f => !!f.project },
  manual: { label: 'set by a person', test: f => ['manual', 'confirmed'].includes(f.extracted_by) },
  implausible: { label: 'implausible', test: f => !!f.implausible },
}

/** basis shown and filtered on: a project assumption reads as such, whatever basis its source had */
const basisOf = (f: FactRow) => (f.project ? 'project_assumption' : f.basis ?? '')
const sourceText = (f: FactRow) => (f.source ? docTitle.value.get(f.source) ?? basename(f.source) : f.extracted_by === 'profile' ? 'company profile' : 'manual entry')
// {{fact:project/key}} is a project assumption's marker (the panel shows it against the company value it replaces);
// any other fact in a project has the company value, so its plain marker
const marker = (f: FactRow) => `{{fact:${f.project ? `${f.project}/` : ''}${f.key}}}`
// the Basis column names the basis; the chip marks only a project assumption (its value differs from the company's)
const chipStatus = (f: FactRow) => (f.project ? 'project_assumption' : null)
const num = (v: string) => (/^-?\d+(\.\d+)?$/.test(v) ? Number(v) : null)

const rows = computed(() => {
  let r = all.value
  if (category.value) r = r.filter(f => f.category === category.value)
  if (entity.value) r = r.filter(f => f.entity_id === entity.value)
  if (basis.value) r = r.filter(f => basisOf(f) === basis.value)
  if (status.value) r = r.filter(STATUSES[status.value].test)
  const s = search.value.trim().toLowerCase()
  // search covers the label, the key, the entity and the source
  if (s) r = r.filter(f => `${f.label} ${f.key} ${f.entity_id ?? ''} ${f.source} ${sourceText(f)}`.toLowerCase().includes(s))
  if (sort.value) {
    const { col, dir } = sort.value
    const text = (f: FactRow) => (col === 'label' ? f.label : col === 'entity' ? f.entity_id ?? '' : col === 'basis' ? basisOf(f) : col === 'source' ? sourceText(f) : '')
    r = [...r].sort((a, b) => {
      if (col === 'value') {
        const x = num(a.value), y = num(b.value)
        if (x !== null && y !== null) return (x - y) * dir
        return (x === null ? 1 : 0) - (y === null ? 1 : 0) || a.value.localeCompare(b.value) * dir
      }
      return text(a).localeCompare(text(b)) * dir
    })
  }
  return r
})
const countLine = computed(() => projectId.value
  ? `${rows.value.length} of ${all.value.length} facts in ${project.value?.name ?? projectId.value}`
  : `${rows.value.length} of ${all.value.length} facts`)
const filtered = computed(() => !!(category.value || entity.value || basis.value || status.value || search.value.trim()))
function clear() { category.value = entity.value = basis.value = status.value = search.value = '' }

function openEvidence(f: FactRow) { ev.open(marker(f), 'facts') }
function openSource(f: FactRow) { if (f.source) router.push({ path: docPath(f.source) }) }
function openIssue(f: FactRow) { router.push({ name: 'issues', query: { issue: f.issues[0] } }) }
function menu(f: FactRow) {
  return [
    { label: 'Open evidence', run: () => openEvidence(f) },
    ...(f.source ? [{ label: 'Open source document', run: () => openSource(f) }] : []),
    ...(f.issues.length ? [{ label: f.issues.length > 1 ? 'Open the first data issue' : 'Open the data issue', run: () => openIssue(f) }] : []),
  ]
}
const projectNames = (f: FactRow) => f.projects.map(pid => projects.data.value?.find(p => p.id === pid)?.name ?? pid).join('\n')
function pickProject(e: Event) { const v = (e.target as HTMLSelectElement).value; setProject(v || null) }
</script>

<template>
  <div class="page">
    <div class="title-row">
      <h1>{{ t.nav.facts }}</h1>
      <span class="count" data-testid="fact-count">{{ countLine }}</span>
    </div>

    <Banner v-if="projectId" type="project-scope">
      Project scope: {{ project?.name ?? projectId }} · only the project's facts are listed; its project assumptions replace the company values.
    </Banner>

    <div class="filterbar">
      <label class="fb-search"><Search aria-hidden="true" />
        <input v-model="search" type="search" placeholder="Search fact, key, entity or source" aria-label="Search facts"></label>
      <select v-model="category" class="fb-select" :class="{ set: category }" aria-label="Category" @change="entity = ''"><option value="">Category</option>
        <option v-for="x in categories" :key="x" :value="x">{{ humanize(x) }}</option></select>
      <select v-model="entity" class="fb-select" :class="{ set: entity }" aria-label="Entity"><option value="">Entity</option>
        <option v-for="x in entities" :key="x" :value="x">{{ x }}</option></select>
      <select v-model="basis" class="fb-select" :class="{ set: basis }" aria-label="Basis"><option value="">Basis</option>
        <option v-for="x in bases" :key="x" :value="x">{{ t.status[x] ?? humanize(x) }}</option></select>
      <select v-model="status" class="fb-select" :class="{ set: status }" aria-label="Status"><option value="">Status</option>
        <option v-for="(s, k) in STATUSES" :key="k" :value="k">{{ s.label }}</option></select>
      <button v-if="projectId" type="button" class="fb-chip" data-testid="clear-project" :title="'Show all projects'" @click="setProject(null)">
        Project: {{ project?.name ?? projectId }}<X aria-hidden="true" /></button>
      <select v-else class="fb-select" aria-label="Project" value="" @change="pickProject">
        <option value="">Project: All</option>
        <option v-for="p in activeProjects" :key="p.id" :value="p.id">Project: {{ p.name }}</option>
      </select>
      <span class="spacer" />
      <button v-if="filtered" type="button" class="btn ghost" data-testid="clear-filters" @click="clear">Clear filters</button>
    </div>

    <QueryState :loading="facts.isLoading.value" :error="facts.error.value" :empty="!rows.length"
      :empty-text="filtered ? 'No fact matches these filters.' : projectId ? 'This project has no facts yet.' : 'No facts yet. Ingest the corpus first.'"
      @retry="facts.refetch()">
      <div class="table-wrap">
        <table class="data" data-testid="fact-table">
          <colgroup><col class="c-fact"><col class="c-val"><col class="c-ent"><col class="c-basis"><col class="c-src"><col class="c-status"><col v-if="!projectId" class="c-proj"><col class="c-act"></colgroup>
          <thead><tr>
            <SortTh col="label" :sort="sort" @sort="s => sort = s">Fact</SortTh>
            <SortTh col="value" :sort="sort" @sort="s => sort = s">Value</SortTh>
            <SortTh col="entity" :sort="sort" @sort="s => sort = s">Entity</SortTh>
            <SortTh col="basis" :sort="sort" @sort="s => sort = s">Basis</SortTh>
            <SortTh col="source" :sort="sort" @sort="s => sort = s">Source</SortTh>
            <!-- in a project scope every row belongs to it: no Projects column -->
            <th>Status</th><th v-if="!projectId">Projects</th><th class="actions"><span class="sr-only">Actions</span></th>
          </tr></thead>
          <tbody>
            <tr v-for="f in rows" :key="f.key" :data-fact="f.key">
              <td class="fact-cell"><div class="fact-label" :title="f.label">{{ f.label }}</div><div class="fact-key mono" :title="f.key">{{ f.key }}</div></td>
              <td><ValueCell :value="f.value" :unit="f.unit" :marker="marker(f)" from="facts" :status="chipStatus(f)" /></td>
              <td><EntityChip v-if="f.entity_id" :id="f.entity_id" /><span v-else class="secondary">—</span></td>
              <td class="secondary basis-cell">{{ t.status[basisOf(f)] ?? humanize(basisOf(f)) }}<template v-if="f.period"> · {{ f.period }}</template></td>
              <td class="src-cell">
                <RouterLink v-if="f.source" :to="{ path: docPath(f.source) }" :title="[f.source, f.locator].filter(Boolean).join('\n')">{{ sourceText(f) }}</RouterLink>
                <span v-else class="secondary">{{ sourceText(f) }}</span>
                <span v-if="f.sources > 1" class="more" :title="`${f.sources} sources give this value`">+{{ f.sources - 1 }}</span>
              </td>
              <td>
                <span class="chips">
                  <StatusBadge v-if="f.conflicts" status="conflict" :title="`${f.conflicts} current source${f.conflicts === 1 ? '' : 's'} disagree${f.conflicts === 1 ? 's' : ''}`" />
                  <StatusBadge v-if="f.project" status="project_assumption" />
                  <StatusBadge v-if="f.implausible" status="unverified" :title="`implausible: ${f.implausible}`" />
                  <RouterLink v-if="f.issues.length" class="issue-link" :to="{ name: 'issues', query: { issue: f.issues[0] } }" data-testid="fact-issue">
                    {{ f.issues.length }} open issue{{ f.issues.length === 1 ? '' : 's' }}</RouterLink>
                  <span v-if="!f.conflicts && !f.project && !f.implausible && !f.issues.length" class="secondary">—</span>
                </span>
              </td>
              <td v-if="!projectId">
                <!-- one chip and "+N" (the full list in the tooltip), so the row stays one line -->
                <span v-if="f.projects.length" class="chips nowrap" :title="projectNames(f)">
                  <ProjectChip :id="f.projects[0]" /><span v-if="f.projects.length > 1" class="more">+{{ f.projects.length - 1 }}</span></span>
                <span v-else class="secondary">—</span>
              </td>
              <td class="actions"><RowMenu :label="`Actions for ${f.label}`" :items="menu(f)" /></td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>
  </div>
</template>

<style scoped>
table.data { table-layout: fixed; }
/* the fact takes the room the fixed columns leave */
.c-fact { width: auto; } .c-val { width: 120px; } .c-ent { width: 110px; } .c-basis { width: 140px; }
.c-src { width: 160px; } .c-status { width: 140px; } .c-proj { width: 170px; } .c-act { width: 48px; }
td { overflow: hidden; text-overflow: ellipsis; }
.fact-label, .fact-key { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fact-key { font-size: var(--font-size-xs); color: var(--text-tertiary); }
.src-cell, .basis-cell { white-space: nowrap; }
.src-cell a { color: var(--text-primary); }
.src-cell a:hover { color: var(--text-link); }
.more { margin-left: 6px; font-size: var(--font-size-xs); color: var(--text-secondary); }
.chips { display: flex; gap: 4px; flex-wrap: wrap; align-items: center; }
.chips.nowrap { flex-wrap: nowrap; min-width: 0; }
.chips.nowrap :deep(.chip) { min-width: 0; }
.src-cell { overflow: hidden; text-overflow: ellipsis; }
.issue-link { font-size: var(--font-size-xs); }
</style>
