<script setup lang="ts">
// A citation chip for a marker whose value is not in hand (dependencies, facts of a flag, competing values):
// resolves it through GET /api/evidence (cached) and opens it in the evidence panel on click.
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { get } from '@/api/client'
import type { EvidenceResolved, EvidenceTarget } from '@/api/types'
import { formatValue, fullValue } from '@/lib/format'
import { resolvedStatus } from '@/lib/citedText'
import { useEvidence } from '@/composables/useEvidence'

const props = defineProps<{ marker: string; from?: string; status?: string }>()
const ev = useEvidence()
const q = useQuery({
  queryKey: computed(() => ['evidence', props.marker]),
  queryFn: () => get<EvidenceTarget>('/evidence', { marker: props.marker }),
  staleTime: 60_000, retry: false,
})
const res = computed(() => (q.data.value && q.data.value.kind !== 'document' && q.data.value.kind !== 'flag' ? q.data.value as EvidenceResolved : null))
const st = computed(() => props.status ?? (res.value ? resolvedStatus(props.marker, res.value.qualifiers, res.value.status) : 'pending'))
const LABEL: Record<string, string> = { what_if: 'what-if', project_assumption: 'project', assumption: 'assumption' }
</script>

<template>
  <button v-if="res" type="button" class="cite" :class="`st-${st}`" :title="fullValue(res.value, res.unit)"
    @click.stop="ev.open(marker, from)">{{ formatValue(res.value, res.unit) }}<span v-if="LABEL[st]" class="cite-label">· {{ LABEL[st] }}</span></button>
  <span v-else-if="q.isLoading.value" class="cite st-pending">…</span>
  <button v-else type="button" class="cite st-unverified" @click.stop="ev.open(marker, from)">value</button>
</template>
