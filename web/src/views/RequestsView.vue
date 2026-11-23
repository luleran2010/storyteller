<script setup lang="ts">
// Data requests: values someone was asked for because a calculation needs them and the facts do not have them.
// Asked of me (me, or the person I am in the documents) · Asked by me · All; a status filter and the project scope from
// the switcher. A request closes by itself when its value arrives (a manual value, or a new document and re-ingest);
// an answered one shows where the value came from and offers to run the calculation it was for.
import { computed, ref } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Copy } from 'lucide-vue-next'
import { get, post } from '@/api/client'
import type { DataRequest, User } from '@/api/types'
import { useScope } from '@/composables/useScope'
import { useCrumbs } from '@/composables/useCrumbs'
import { useUrlFilters } from '@/composables/useUrlFilters'
import { useEvidence } from '@/composables/useEvidence'
import { useSession } from '@/stores/session'
import { basename, formatDate } from '@/lib/format'
import ProjectChip from '@/components/ProjectChip.vue'
import QueryState from '@/components/QueryState.vue'
import WhatIfDialog from '@/components/WhatIfDialog.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.requests }])
const { projectId } = useScope()
const session = useSession()
const ev = useEvidence()
const qc = useQueryClient()

type View = 'asked_of' | 'asked_by' | 'all'
const filters = useUrlFilters()
const view = filters.text<View>('view', 'asked_of', ['asked_of', 'asked_by', 'all'])
const status = filters.text<'open' | 'answered' | 'cancelled' | 'any'>('status', 'open', ['open', 'answered', 'cancelled', 'any'])
const apiStatus = computed(() => (status.value === 'any' ? '' : status.value))
const users = useQuery({ queryKey: ['demo-users'], queryFn: () => get<User[]>('/auth/users'), staleTime: Infinity })

function listQuery(v: View) {
  return useQuery({
    queryKey: computed(() => ['requests', { view: v, status: apiStatus.value, project: projectId.value ?? '' }]),
    queryFn: () => get<DataRequest[]>('/requests', { view: v, status: apiStatus.value, project: projectId.value ?? '' }),
  })
}
const queries: Record<View, ReturnType<typeof listQuery>> = { asked_of: listQuery('asked_of'), asked_by: listQuery('asked_by'), all: listQuery('all') }
const q = computed(() => queries[view.value])
const rows = computed(() => q.value.data.value ?? [])
const count = (v: View) => queries[v].data.value?.length ?? 0

const userName = (id: string) => users.data.value?.find(u => u.id === id)?.name ?? id
// someone with a login sees the request here; anyone else gets the message from the requester
const hasLogin = (r: DataRequest) => r.recipient_kind === 'user'
  || (r.recipient_kind === 'entity' && !!users.data.value?.some(u => u.person === r.recipient_id))
const canCancel = (r: DataRequest) => r.status === 'open'
  && (r.requested_by === session.user?.id || ['analyst', 'head'].includes(session.user?.role ?? ''))
const STATUS_TONE: Record<string, string> = { open: 'tone-warning', answered: 'tone-success', cancelled: 'tone-neutral' }

function paramsText(p: Record<string, unknown>) {
  return Object.entries(p).map(([k, v]) => `${k} ${Array.isArray(v) ? v.join(', ') : v}`).join(' · ')
}
function source(r: DataRequest) {
  const s = r.answer_source
  if (!s) return ''
  return s.startsWith('manual:') ? `manual value by ${userName(s.slice(7))}` : basename(s)
}
// the value, in the evidence panel (a curve or a group of values has no single fact to show)
function factMarker(r: DataRequest) {
  const key = r.fact_key.split('|')[0]
  return key.includes('*') ? null : `{{fact:${r.project_id ? `${r.project_id}/` : ''}${key}}}`
}

// cancel with a reason, inline in the row
const cancelling = ref<number | null>(null)
const reason = ref('')
const rowError = ref('')
async function cancel(r: DataRequest) {
  rowError.value = ''
  try {
    await post(`/requests/${r.id}/cancel`, { reason: reason.value })
    cancelling.value = null; reason.value = ''
    qc.invalidateQueries({ queryKey: ['requests'] })
  } catch (e) { rowError.value = (e as Error).message }
}

const copiedId = ref<number | null>(null)
async function copy(r: DataRequest) {
  const text = `${r.message ?? r.label}${r.due_date ? `\n\nWe would need it by ${r.due_date}.` : ''}`
  try { await navigator.clipboard.writeText(text); copiedId.value = r.id } catch { copiedId.value = null }
}

const running = ref<DataRequest | null>(null)
</script>

<template>
  <div class="page">
    <div class="title-row">
      <h1>{{ t.nav.requests }}</h1>
      <span class="count">values asked for because a calculation needs them  ·  a request closes when its value arrives</span>
    </div>
    <div class="tabs" role="tablist" aria-label="Requests">
      <button role="tab" :aria-selected="view === 'asked_of'" data-testid="tab-asked-of" @click="view = 'asked_of'">Asked of me · {{ count('asked_of') }}</button>
      <button role="tab" :aria-selected="view === 'asked_by'" data-testid="tab-asked-by" @click="view = 'asked_by'">Asked by me · {{ count('asked_by') }}</button>
      <button role="tab" :aria-selected="view === 'all'" data-testid="tab-all" @click="view = 'all'">All · {{ count('all') }}</button>
    </div>
    <div class="filterbar">
      <select v-model="status" class="fb-select" :class="{ set: status }" aria-label="Status" data-testid="request-status">
        <option value="open">Status: open</option><option value="answered">Status: answered</option>
        <option value="cancelled">Status: cancelled</option><option value="any">Status: all</option></select>
      <span class="spacer" />
      <span class="caption">To ask for a value, open Run a calculation on the Calculations page: missing inputs have a Request button.</span>
    </div>
    <QueryState :loading="q.isLoading.value" :error="q.error.value" :empty="!rows.length"
      :empty-text="view === 'asked_of' ? 'Nobody has asked you for a value.' : 'No requests match.'" @retry="q.refetch()"
      :empty-hint="view === 'asked_by' ? 'When a calculation lacks an input, use its Request button to ask a colleague or supplier; the request is listed here until the value arrives.'
        : view === 'asked_of' ? 'Requests from colleagues appear here with the calculation that needs the value.' : 'Change the status filter to see answered or cancelled requests.'">
      <template v-if="view === 'asked_by' && session.can('calc')" #empty-action>
        <RouterLink class="btn" :to="{ name: 'calcs', query: { run: '1' } }">Run a calculation</RouterLink>
      </template>
      <div class="table-wrap">
        <table class="data" data-testid="requests-table">
          <thead><tr><th>What</th><th>For</th><th>Asked</th><th>By</th><th>When</th><th>Status</th><th /></tr></thead>
          <tbody>
            <tr v-for="r in rows" :key="r.id" data-testid="request-row">
              <td class="what"><div class="label">{{ r.label }}</div><code class="caption mono">{{ r.fact_key }}</code>
                <div v-if="r.message" class="caption msg" :title="r.message">{{ r.message }}</div></td>
              <td><div v-if="r.module">{{ r.module }}</div><div class="caption">{{ paramsText(r.params) }}</div>
                <ProjectChip v-if="r.project_id" :id="r.project_id" /></td>
              <td>{{ r.recipient_name }}<div class="caption">{{ r.recipient_kind === 'user' ? 'app user' : r.recipient_kind === 'entity' ? (r.recipient_id?.startsWith('person:') ? 'person' : 'organisation') : 'typed name' }}</div></td>
              <td>{{ userName(r.requested_by) }}</td>
              <td class="nowrap">{{ formatDate(r.created_at) }}<div v-if="r.due_date" class="caption">needed by {{ formatDate(r.due_date) }}</div></td>
              <td><span class="badge" :class="STATUS_TONE[r.status]">{{ t.status[r.status] ?? r.status }}</span>
                <div v-if="r.status === 'answered'" class="caption">{{ source(r) }}<template v-if="r.closed_at">, {{ formatDate(r.closed_at) }}</template></div>
                <div v-else-if="r.status === 'cancelled'" class="caption">{{ r.cancel_reason }}</div></td>
              <td class="acts">
                <template v-if="r.status === 'answered'">
                  <button v-if="factMarker(r)" type="button" class="btn sm" @click="ev.open(factMarker(r)!, 'requests')">Show value</button>
                  <button v-if="r.module" type="button" class="btn sm primary" data-testid="request-run" @click="running = r">Run calculation</button>
                </template>
                <template v-else-if="r.status === 'open'">
                  <button v-if="!hasLogin(r)" type="button" class="btn sm ghost" :title="'Copy the message to send it'" @click="copy(r)">
                    <Copy class="ico" />{{ copiedId === r.id ? 'Copied' : 'Copy message' }}</button>
                  <template v-if="canCancel(r)">
                    <button v-if="cancelling !== r.id" type="button" class="btn sm ghost" data-testid="request-cancel" @click="cancelling = r.id; reason = ''; rowError = ''">{{ t.common.cancel }} request</button>
                    <form v-else class="cancel-form" @submit.prevent="cancel(r)">
                      <input v-model="reason" class="input" :placeholder="t.common.reason" :aria-label="t.common.reason" data-testid="cancel-reason">
                      <button type="submit" class="btn sm danger" :disabled="!reason.trim()">Cancel it</button>
                      <button type="button" class="btn sm" @click="cancelling = null">Keep</button>
                      <span v-if="rowError" class="caption fg-error">{{ rowError }}</span>
                    </form>
                  </template>
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>
    <WhatIfDialog v-if="running" :project="running.project_id" :module="running.module ?? undefined" :params="running.params" @close="running = null" />
  </div>
</template>

<style scoped>
.ico { width: 14px; height: 14px; }
.nowrap { white-space: nowrap; }
.what { max-width: 360px; }
.what code { word-break: break-all; }
.msg { max-width: 360px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.acts { white-space: nowrap; }
.acts .btn + .btn { margin-left: var(--space-1); }
.cancel-form { display: flex; gap: var(--space-1); align-items: center; flex-wrap: wrap; }
.cancel-form .input { width: 180px; }
.fg-error { color: var(--status-error-fg); }
</style>
