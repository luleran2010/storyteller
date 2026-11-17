<script setup lang="ts">
// ST / EvidenceItem (current · superseded): file icon, document title, status badge; locator · date; the quoted
// passage with a left bar; for a rejected alternative "Rejected: <reason>". Clicking opens the document location.
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { FileText } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { Document, Evidence } from '@/api/types'
import { basename, formatDate, formatValue } from '@/lib/format'
import StatusBadge from './StatusBadge.vue'

const props = defineProps<{ evidence: Evidence; rejection?: string | null; value?: string | null; unit?: string | null }>()
const emit = defineEmits<{ open: [marker: string] }>()
// document titles come from the cached document list; the file name is the fallback
const docs = useQuery({ queryKey: ['documents', {}], queryFn: () => get<Document[]>('/documents'), staleTime: 300_000 })
const title = computed(() => docs.data.value?.find(d => d.id === props.evidence.source)?.title ?? basename(props.evidence.source))
const meta = computed(() => [props.evidence.locator, props.evidence.doc_date ? formatDate(props.evidence.doc_date) : null].filter(Boolean).join('  ·  '))
const status = computed(() => props.evidence.status ?? 'unknown')
const marker = computed(() => `[${props.evidence.source}${props.evidence.locator ? `#${props.evidence.locator}` : ''}]`)
</script>

<template>
  <button type="button" class="ev-item card" :class="`s-${status}`" @click="emit('open', marker)">
    <span class="head">
      <FileText class="ico" aria-hidden="true" />
      <span class="doc">{{ title }}</span>
      <StatusBadge v-if="status !== 'unknown'" :status="status" />
    </span>
    <span v-if="meta || value" class="meta">{{ value ? `${formatValue(value, unit)}  ·  ` : '' }}{{ meta }}</span>
    <span v-if="evidence.quote" class="quote">“{{ evidence.quote }}”</span>
    <span v-if="rejection" class="rejection">Rejected: {{ rejection }}</span>
  </button>
</template>

<style scoped>
/* 388 wide, bg.surface, border.subtle, radius 8, padding 10 12, gap 6 */
.ev-item {
  display: flex; flex-direction: column; gap: 6px; width: 100%; padding: 10px var(--space-3); text-align: left;
  font: inherit; color: inherit; background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); cursor: pointer;
}
.ev-item:hover { border-color: var(--border-default); }
.head { display: flex; align-items: center; gap: 6px; }
.ico { width: 16px; height: 16px; flex: none; color: var(--icon-default); }
.doc { flex: 1; min-width: 0; font-weight: var(--font-weight-semibold); color: var(--text-primary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.s-superseded .doc, .s-expired .doc { color: var(--text-tertiary); }
.meta, .rejection { font-size: var(--font-size-xs); line-height: 1.33; color: var(--text-tertiary); }
/* quote: 3 px bar, padding-left 11; the current source's bar is action.primary, others border.default */
.quote { display: block; padding-left: 11px; border-left: 3px solid var(--border-default); color: var(--text-secondary); }
.s-current .quote { border-left-color: var(--action-primary); }
</style>
