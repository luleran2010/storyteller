<script setup lang="ts">
// Narrative list (plan 3.5): status (draft, approved, outdated), flags (open / overridden), filtered by project;
// "New narrative" opens the request (also pre-filled from the chat hand-off: ?new=1&request=...).
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Plus, Flag } from 'lucide-vue-next'
import { get, post } from '@/api/client'
import type { Narrative, NarrativeRow } from '@/api/types'
import { useScope, useProjects } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useSession } from '@/stores/session'
import { formatDate } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.narratives }])
const route = useRoute()
const router = useRouter()
const qc = useQueryClient()
const session = useSession()
const { projectId } = useScope()
const projects = useProjects()

const q = useQuery({
  queryKey: computed(() => ['narratives', projectId.value ?? '']),
  queryFn: () => get<NarrativeRow[]>('/narratives', projectId.value ? { project: projectId.value } : {}),
})

const AUDIENCES: Record<string, string> = { customer: 'Customer', report: 'Annual report / auditor', management: 'Management' }
function status(n: NarrativeRow) { return n.outdated ? 'outdated' : n.status === 'created' ? 'draft' : n.status }

// -- request (plan 3.5 step 1) ------------------------------------------------------------------------------------
const open = ref(false)
const request = ref('')
const audience = ref('customer')
const project = ref<string>('')
const busy = ref(false)
const error = ref('')
// the annual report is always company level (plan 3.5, rule 6)
watch(audience, a => { if (a === 'report') project.value = '' })
watch(() => route.query.new, v => {
  if (v) {
    open.value = true
    request.value = typeof route.query.request === 'string' ? route.query.request : ''
    project.value = projectId.value ?? ''
  }
}, { immediate: true })
function start() { open.value = true; request.value = ''; project.value = projectId.value ?? ''; error.value = '' }
function close() {
  open.value = false
  if (route.query.new) { const q2 = { ...route.query }; delete q2.new; delete q2.request; router.replace({ query: q2 }) }
}
async function create() {
  busy.value = true; error.value = ''
  try {
    const n = await post<Narrative>('/narratives', { request: request.value, audience: audience.value, project: project.value || null })
    qc.invalidateQueries({ queryKey: ['narratives'] })
    open.value = false
    router.push({ name: 'narrative', params: { id: n.id }, query: { plan: '1', ...(projectId.value ? { project: projectId.value } : {}) } })
  } catch (e) { error.value = (e as Error).message } finally { busy.value = false }
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1>{{ t.nav.narratives }}</h1><div class="sub">Texts built from a reviewed content plan. Every number links to its evidence; approval records the sentence-flag overrides.</div></div>
      <button class="btn primary" :disabled="!session.can('narrative')" :title="session.can('narrative') ? undefined : t.common.notAllowed" data-testid="new-narrative" @click="start">
        <Plus class="ico" />New narrative</button>
    </div>
    <QueryState :loading="q.isLoading.value" :error="q.error.value" :empty="!q.data.value?.length" empty-text="No narratives yet." @retry="q.refetch()">
      <div class="table-wrap">
        <table class="data" data-testid="narrative-table">
          <thead><tr><th>Request</th><th>Audience</th><th>Project</th><th>Status</th><th>Flags</th><th>Updated</th></tr></thead>
          <tbody>
            <tr v-for="n in q.data.value" :key="n.id" class="clickable" tabindex="0" @click="router.push({ name: 'narrative', params: { id: n.id } })"
              @keydown.enter="router.push({ name: 'narrative', params: { id: n.id } })">
              <td class="req"><RouterLink :to="{ name: 'narrative', params: { id: n.id } }" @click.stop>{{ n.request }}</RouterLink></td>
              <td class="caption">{{ AUDIENCES[n.audience] ?? n.audience }}</td>
              <td><ProjectChip v-if="n.project_id" :id="n.project_id" /><StatusBadge v-else status="company" /></td>
              <td><StatusBadge :status="status(n)" /></td>
              <td>
                <span v-if="n.flags_open" class="badge tone-warning"><Flag />{{ n.flags_open }} open</span>
                <span v-if="n.flags_overridden" class="badge tone-neutral"><Flag />{{ n.flags_overridden }} overridden</span>
                <span v-if="!n.flags_open && !n.flags_overridden" class="caption">—</span>
              </td>
              <td class="caption">{{ formatDate(n.updated_at, true) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>

    <Teleport to="body">
      <div v-if="open" class="scrim" @click.self="close">
        <form class="dialog panel" role="dialog" aria-modal="true" aria-label="New narrative" @submit.prevent="create">
          <h2>New narrative</h2>
          <label class="field"><span>Audience</span>
            <select v-model="audience" class="select" data-testid="audience"><option v-for="(l, k) in AUDIENCES" :key="k" :value="k">{{ l }}</option></select></label>
          <label class="field"><span>What should the text say?</span>
            <textarea v-model="request" class="textarea" rows="4" data-testid="request" placeholder="e.g. Customer statement on the fuel consumption of the W-32DF engines for NordShip" /></label>
          <label class="field"><span>Project</span>
            <select v-model="project" class="select" :disabled="audience === 'report'">
              <option value="">None (company level)</option>
              <option v-for="p in projects.data.value ?? []" :key="p.id" :value="p.id">{{ p.name }}</option></select>
            <span v-if="audience === 'report'" class="caption">Annual report texts are always company level.</span>
            <span v-else-if="project" class="caption">Values are taken in the project's scope, including its project assumptions.</span>
          </label>
          <div v-if="error" class="badge tone-error err" role="alert">{{ error }}</div>
          <div class="row end">
            <button type="button" class="btn" @click="close">{{ t.common.cancel }}</button>
            <button type="submit" class="btn primary" :disabled="busy || !request.trim()" data-testid="create-narrative">Create and propose a plan</button>
          </div>
        </form>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.ico { width: 16px; height: 16px; }
.req { max-width: 520px; }
.badge + .badge { margin-left: 4px; }
.scrim { position: fixed; inset: 0; z-index: 150; display: grid; place-items: center; background: rgb(0 0 0 / 0.4); }
.dialog { width: min(var(--size-dialog), 92vw); padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-3); }
.end { justify-content: flex-end; }
.err { height: auto; padding: var(--space-2); white-space: normal; }
</style>
