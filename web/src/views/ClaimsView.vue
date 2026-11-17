<script setup lang="ts">
// Claim register (plan 3.7): id, text, status, reason or basis, where it is used; search by text so sales can check a
// phrase before using it. Decisions are limited to the head of sustainability.
import { computed, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { get } from '@/api/client'
import type { Claim, Issue } from '@/api/types'
import { useCrumbs } from '@/composables/useCrumbs'
import { useSession } from '@/stores/session'
import { docPath } from '@/router'
import { basename } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import QueryState from '@/components/QueryState.vue'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.claims }])
const session = useSession()
const search = ref('')
const status = ref('')
const claims = useQuery({ queryKey: ['claims'], queryFn: () => get<Claim[]>('/claims') })
// where a claim is used in outgoing material: the claim-usage issues (open and resolved)
const usage = useQuery({
  queryKey: ['issues', { type: 'unsupported_claim', status: 'all' }],
  queryFn: async () => [...await get<Issue[]>('/issues', { type: 'unsupported_claim', status: 'open' }), ...await get<Issue[]>('/issues', { type: 'unsupported_claim', status: 'resolved' })],
})
function usedIn(id: string) {
  return (usage.data.value ?? []).map(i => ({ i, d: JSON.parse(i.details_json ?? '{}') as { claim?: string; doc?: string } })).filter(x => x.d.claim === id)
}
const words = computed(() => search.value.toLowerCase().split(/\s+/).filter(w => w.length > 2))
const rows = computed(() => (claims.data.value ?? [])
  .filter(c => !status.value || c.status === status.value)
  .map(c => ({ c, score: words.value.filter(w => c.text.toLowerCase().includes(w)).length }))
  .filter(x => !words.value.length || x.score > 0)
  .sort((a, b) => b.score - a.score || a.c.id.localeCompare(b.c.id))
  .map(x => x.c))
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1>{{ t.nav.claims }}</h1><div class="sub">Approved claims may be used in customer and report texts. Check a phrase before you use it.</div></div>
    </div>
    <div class="toolbar">
      <input v-model="search" class="input search" type="search" placeholder="Check a phrase, e.g. “zero-emission ready”" aria-label="Search claims" data-testid="claim-search">
      <select v-model="status" class="select" aria-label="Status"><option value="">Any status</option>
        <option value="approved">approved</option><option value="pending">pending</option><option value="rejected">rejected</option></select>
    </div>
    <QueryState :loading="claims.isLoading.value" :error="claims.error.value" :empty="!rows.length" :empty-text="search ? 'No claim in the register matches this phrase. Do not use it without a claim review.' : undefined" @retry="claims.refetch()">
      <div class="table-wrap">
        <table class="data" data-testid="claim-table">
          <thead><tr><th>Id</th><th>Claim</th><th>Status</th><th>Reason / basis</th><th>Used in</th><th /></tr></thead>
          <tbody>
            <tr v-for="c in rows" :key="c.id">
              <td class="mono">{{ c.id }}</td>
              <td class="text">{{ c.text }}</td>
              <td><StatusBadge :status="c.status ?? 'unknown'" /></td>
              <td class="caption">{{ c.reason ?? c.basis ?? '—' }}</td>
              <td class="caption">
                <div v-for="u in usedIn(c.id)" :key="u.i.id">
                  <RouterLink v-if="u.d.doc" :to="{ path: docPath(u.d.doc) }">{{ basename(u.d.doc) }}</RouterLink>
                  <RouterLink :to="{ name: 'issues', query: { issue: u.i.id } }"> · issue {{ u.i.status }}</RouterLink>
                </div>
                <span v-if="!usedIn(c.id).length">—</span>
              </td>
              <td class="acts">
                <template v-if="session.can('approve')">
                  <button class="btn sm" disabled title="Not available yet: claims come from the claim register document; the API has no decision endpoint">Decide</button>
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>
  </div>
</template>

<style scoped>
.search { width: 380px; }
.text { max-width: 520px; }
.acts { text-align: right; }
</style>
