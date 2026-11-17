<script setup lang="ts">
// Data issues review queue (plan 3.3): grouped by entity, sorted by impact (headline traces that depend on the fact),
// filtered by type, status, entity and project; the selected issue opens beside the list (?issue=).
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { ScrollText } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { Issue } from '@/api/types'
import { useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { humanize } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import IssueDetail from '@/components/IssueDetail.vue'
import QueryState from '@/components/QueryState.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.issues }])
const route = useRoute()
const router = useRouter()
const { projectId } = useScope()
const type = ref(typeof route.query.type === 'string' ? route.query.type : '')
const status = ref('open')
const entity = ref('')

type Row = Issue & { impact: number; dependent_traces: number }
const query = computed(() => ({ type: type.value, status: status.value || 'all', entity: entity.value, project: projectId.value ?? '' }))
const q = useQuery({
  queryKey: computed(() => ['issues', query.value]),
  queryFn: async () => {
    const { status: s, ...rest } = query.value
    if (s !== 'all') return get<Row[]>('/issues', { ...rest, status: s })
    const [open, resolved] = await Promise.all([get<Row[]>('/issues', { ...rest, status: 'open' }), get<Row[]>('/issues', { ...rest, status: 'resolved' })])
    return [...open, ...resolved]
  },
})
const selected = computed(() => (typeof route.query.issue === 'string' ? route.query.issue : null))
function select(id: string) { router.replace({ query: { ...route.query, issue: id } }) }

const entities = computed(() => [...new Set((q.data.value ?? []).map(i => i.entity_id).filter(Boolean) as string[])].sort())
const groups = computed(() => {
  const by = new Map<string, Row[]>()
  for (const i of q.data.value ?? []) {
    const k = i.entity_id ?? '(no entity)'
    by.set(k, [...(by.get(k) ?? []), i])
  }
  const sev = (s: string) => (s === 'high' ? 0 : s === 'medium' ? 1 : 2)
  return [...by.entries()]
    .map(([k, items]) => ({ entity: k, items: items.sort((a, b) => b.impact - a.impact || sev(a.severity) - sev(b.severity)),
      impact: items.reduce((n, i) => n + i.impact, 0) }))
    .sort((a, b) => b.impact - a.impact || b.items.length - a.items.length)
})
</script>

<template>
  <div class="issues" :class="{ split: !!selected }">
    <div class="list page">
      <div class="page-header">
        <div><h1>{{ t.nav.issues }}</h1>
          <div class="sub">Conflicts, implausible values, coverage gaps and unapproved claims. Sorted by impact on reported figures.</div></div>
        <RouterLink class="btn" :to="{ name: 'audit' }"><ScrollText class="ico" />Audit log</RouterLink>
      </div>
      <div class="toolbar">
        <select v-model="type" class="select" aria-label="Type"><option value="">All types</option>
          <option v-for="x in ['conflict', 'plausibility', 'coverage', 'missing_context', 'unsupported_claim']" :key="x" :value="x">{{ humanize(x) }}</option></select>
        <select v-model="status" class="select" aria-label="Status" data-testid="issue-status"><option value="open">Open</option><option value="resolved">Resolved</option><option value="">All</option></select>
        <select v-model="entity" class="select" aria-label="Entity"><option value="">Any entity</option>
          <option v-for="e in entities" :key="e" :value="e">{{ e }}</option></select>
        <span class="caption">{{ q.data.value?.length ?? 0 }} issues</span>
      </div>
      <QueryState :loading="q.isLoading.value" :error="q.error.value" :empty="!q.data.value?.length" empty-text="No issues match." @retry="q.refetch()">
        <div class="stack">
          <section v-for="g in groups" :key="g.entity" class="group panel">
            <div class="group-head row"><span class="label">{{ g.entity }}</span><span class="caption">{{ g.items.length }} issue(s)</span></div>
            <button v-for="i in g.items" :key="i.id" class="item" :class="{ active: i.id === selected }" data-testid="issue-row" @click="select(i.id)">
              <div class="row">
                <StatusBadge :status="i.type === 'conflict' ? 'conflict' : i.status === 'open' ? 'open' : 'resolved'" :label="humanize(i.type)" />
                <StatusBadge v-if="i.severity === 'high'" status="mismatch" label="high" />
                <StatusBadge v-if="i.status !== 'open'" status="resolved" />
                <span class="spacer" />
                <span v-if="i.impact" class="caption impact" :title="`${i.impact} reported headline calculation(s) and ${i.dependent_traces} calculation(s) in total use this fact`">
                  affects {{ i.impact }} reported figure(s)</span>
                <span v-else-if="i.dependent_traces" class="caption">{{ i.dependent_traces }} calculation(s)</span>
              </div>
              <div class="text">{{ i.summary }}</div>
            </button>
          </section>
        </div>
      </QueryState>
    </div>
    <aside v-if="selected" class="side" aria-label="Issue detail">
      <div class="row"><span class="spacer" /><button class="btn link sm" @click="router.replace({ query: { ...route.query, issue: undefined } })">{{ t.common.close }}</button></div>
      <IssueDetail :id="selected" :key="selected" />
    </aside>
  </div>
</template>

<style scoped>
.issues { display: grid; grid-template-columns: minmax(0, 1fr); height: 100%; }
.issues.split { grid-template-columns: minmax(420px, 1fr) minmax(0, 1.2fr); }
.list { overflow-y: auto; min-width: 0; }
.split .list { padding-right: var(--space-4); }
.side { border-left: 1px solid var(--border-subtle); background: var(--bg-surface); padding: var(--space-4) var(--space-6); overflow-y: auto; }
.ico { width: 16px; height: 16px; }
.group { overflow: hidden; }
.group-head { padding: var(--space-2) var(--space-3); background: var(--bg-muted); border-bottom: 1px solid var(--border-subtle); gap: var(--space-2); }
.item { display: flex; flex-direction: column; gap: var(--space-1); width: 100%; padding: var(--space-3); text-align: left; font: inherit; color: inherit; background: none; border: 0; border-bottom: 1px solid var(--border-subtle); cursor: pointer; }
.item:last-child { border-bottom: 0; }
.item:hover, .item.active { background: var(--bg-selected); }
.text { color: var(--text-secondary); font-size: var(--font-size-xs); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.impact { color: var(--status-warning-fg); font-weight: var(--font-weight-semibold); }
@media (max-width: 1100px) { .issues.split { grid-template-columns: minmax(0, 1fr); } }
</style>
