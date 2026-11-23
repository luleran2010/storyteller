<script setup lang="ts">
// Document view (plan 3.2): rendered text or table preview, extracted facts highlighted and clickable, superseded
// banner, project membership chips with origin and reason, confirm/reject for suggested memberships.
import { docPath } from '@/router'
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import { MessageCircle, AlertTriangle, ArrowDownToLine } from 'lucide-vue-next'
import { api, get, post } from '@/api/client'
import { useProjects } from '@/composables/useScope'
import type { DocumentDetail } from '@/api/types'
import { useCrumbs } from '@/composables/useCrumbs'
import { useEvidence } from '@/composables/useEvidence'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { basename, formatDate, formatValue, humanize } from '@/lib/format'
import StatusBadge from '@/components/StatusBadge.vue'
import ProjectChip from '@/components/ProjectChip.vue'
import EntityChip from '@/components/EntityChip.vue'
import AuditButton from '@/components/AuditButton.vue'
import QueryState from '@/components/QueryState.vue'
import FactSuggestions from '@/components/FactSuggestions.vue'
import ClaimSuggestions from '@/components/ClaimSuggestions.vue'
import { t } from '@/strings'

const route = useRoute()
const router = useRouter()
const session = useSession()
const ui = useUi()
const qc = useQueryClient()
const ev = useEvidence()
const id = computed(() => String(route.params.id))
const q = useQuery({ queryKey: computed(() => ['document', id.value]), queryFn: () => get<DocumentDetail>(`/documents/${id.value}`) })
const d = computed(() => q.data.value)
useCrumbs(() => [{ label: t.nav.documents, to: { name: 'documents' } }, { label: d.value?.title ?? basename(id.value) }])

const md = new MarkdownIt({ html: false, linkify: true })
const body = ref<HTMLElement>()
const text = computed(() => String(d.value?.text ?? ''))
const isMarkdown = computed(() => ['md', 'txt', 'eml'].includes(String(d.value?.format ?? '')))
const html = computed(() => (isMarkdown.value ? DOMPurify.sanitize(md.render(text.value)) : ''))

// highlight each extracted fact's value in the rendered text (first occurrence after its locator heading)
async function highlight() {
  await nextTick()
  const root = body.value
  if (!root || !d.value) return
  for (const f of d.value.facts) {
    const variants = [...new Set([f.value, Number(f.value).toLocaleString('en-US'), Number(f.value).toString()])].filter(v => v && v !== 'NaN')
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
    let node: Text | null
    // a locator "Heading, line N" starts the search at its heading; a bare "line N" (no heading) searches the whole text
    const heading = f.locator?.includes(",") ? f.locator.split(",")[0].trim().toLowerCase() : ""
    let afterLocator = !heading
    while ((node = walker.nextNode() as Text | null)) {
      if (node.parentElement?.closest('mark')) continue
      if (!afterLocator && node.data.toLowerCase().includes(heading)) afterLocator = true
      if (!afterLocator) continue
      const v = variants.find(x => new RegExp(`(?<![\\d.,])${x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\d])`).test(node!.data))
      if (!v) continue
      const i = node.data.search(new RegExp(`(?<![\\d.,])${v.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\d])`))
      const range = document.createRange()
      range.setStart(node, i); range.setEnd(node, i + v.length)
      const mark = document.createElement('mark')
      mark.className = 'fact'
      mark.dataset.fact = f.key
      mark.title = `${f.key} = ${formatValue(f.value, f.unit)}`
      mark.tabIndex = 0
      range.surroundContents(mark)
      break
    }
  }
  if (typeof route.query.quote === 'string' && route.query.quote) jumpToQuote({ quote: route.query.quote })
  else if (typeof route.query.loc === 'string') {
    const loc = route.query.loc.split(',')[0].trim().toLowerCase()
    const h = [...root.querySelectorAll('h1,h2,h3,h4,th,td,p')].find(e => e.textContent?.toLowerCase().includes(loc))
    h?.scrollIntoView({ block: 'center' }); h?.classList.add('located')
  }
}
watch([html, () => d.value?.facts], highlight)
// "Extracted facts" rows jump to the value in the document (its highlight, else the heading of its locator) and flash it
function jumpTo(f: { key: string; locator?: string | null }) {
  const root = body.value
  if (!root) return
  const mark = root.querySelector<HTMLElement>(`mark.fact[data-fact="${CSS.escape(f.key)}"]`)
  const heading = f.locator?.includes(',') ? f.locator.split(',')[0].trim().toLowerCase() : ''
  const target = mark ?? (heading ? [...root.querySelectorAll<HTMLElement>('h1,h2,h3,h4,th')].find(h => h.textContent?.toLowerCase().includes(heading)) : undefined)
  if (!target) { ui.toast('info', 'The value is not marked in the document text', f.locator ?? undefined); return }
  target.scrollIntoView({ block: 'center', behavior: 'smooth' })
  target.classList.remove('flash'); void target.offsetWidth; target.classList.add('flash')
  mark?.focus({ preventScroll: true })
}
// a suggested fact: find the smallest block whose text contains its quote (punctuation, spacing and table pipes
// ignored), mark the value in it (dashed: not a fact yet) and jump there. Without a value (a claim's sentence, or
// ?quote= from the Claims page) the block itself is the target.
const loose = (x: string) => x.toLowerCase().replace(/[^a-z0-9]+/g, '')
function jumpToQuote(s: { quote: string; value?: string; locator?: string | null }) {
  const root = body.value
  if (!root) return
  const q = loose(s.quote).slice(0, 60)
  const block = [...root.querySelectorAll<HTMLElement>('p,li,tr,td,th,pre,blockquote,h1,h2,h3,h4')]
    .filter(e => q && loose(e.textContent ?? '').includes(q))
    .sort((a, b) => (a.textContent?.length ?? 0) - (b.textContent?.length ?? 0))[0]
  if (!block) { ui.toast('info', 'The quote was not found in the document text', s.locator ?? undefined); return }
  let target: HTMLElement = block
  const variants = s.value ? [...new Set([s.value, Number(s.value).toLocaleString('en-US'), Number(s.value).toString()])].filter(v => v && v !== 'NaN') : []
  const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT)
  let node: Text | null
  while (variants.length && (node = walker.nextNode() as Text | null)) {
    const v = variants.find(x => new RegExp(`(?<![\\d.,])${x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\d])`).test(node!.data))
    if (!v) continue
    const existing = node.parentElement?.closest<HTMLElement>('mark')
    if (existing) { target = existing; break }
    const i = node.data.search(new RegExp(`(?<![\\d.,])${v.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\d])`))
    const range = document.createRange()
    range.setStart(node, i); range.setEnd(node, i + v.length)
    const mark = document.createElement('mark')
    mark.className = 'suggested'
    mark.title = 'Suggested fact, not accepted yet'
    mark.tabIndex = -1
    range.surroundContents(mark)
    target = mark
    break
  }
  target.scrollIntoView({ block: 'center', behavior: 'smooth' })
  target.classList.remove('flash'); void target.offsetWidth; target.classList.add('flash')
  if (!target.hasAttribute('tabindex')) target.setAttribute('tabindex', '-1')    // focusable, so keyboard users land there
  target.focus({ preventScroll: true })
}
function onBodyClick(e: Event) {
  const m = (e.target as HTMLElement).closest<HTMLElement>('mark.fact')
  if (m?.dataset.fact) ev.open(`{{fact:${m.dataset.fact}}}`, 'document')
}

async function decide(pid: string, verb: 'confirm' | 'reject', reason: string) {
  await post(`/projects/${pid}/members/document/${encodeURIComponent(id.value)}/${verb}`, { reason })
  qc.invalidateQueries({ queryKey: ['document', id.value] })
  qc.invalidateQueries({ queryKey: ['members'] })
  ui.toast('success', verb === 'confirm' ? 'Membership confirmed' : 'Suggestion rejected')
}
const projects = useProjects()
const addTo = ref('')
function membersChanged() {
  for (const k of ['document', 'members', 'documents', 'project', 'audit']) qc.invalidateQueries({ queryKey: [k] })
}
async function addToProject(reason: string) {
  await post(`/projects/${addTo.value}/members`, { kind: 'document', object_id: id.value, reason })
  addTo.value = ''
  membersChanged()
  ui.toast('success', 'Added to project')
}
async function removeFrom(pid: string, reason: string) {
  await api('DELETE', `/projects/${pid}/members/document/${id.value}`, { body: { reason } })
  membersChanged()
  ui.toast('success', 'Removed from project; it stays excluded')
}
function askInChat() {
  router.push({ name: 'chat', query: { focus: `document:${id.value}`, ...(typeof route.query.project === 'string' ? { project: route.query.project } : {}) } })
}
</script>

<template>
  <div class="page">
    <QueryState :loading="q.isLoading.value" :error="q.error.value" @retry="q.refetch()">
      <template v-if="d">
        <div class="page-header">
          <div>
            <h1>{{ d.title ?? basename(d.id) }}</h1>
            <div class="row sub">
              <StatusBadge :status="d.status" :title="d.status_reason ?? undefined" />
              <span class="caption">{{ humanize(d.doc_type) }} · {{ formatDate(d.doc_date) }}{{ d.version ? ` · version ${d.version}` : '' }}{{ d.author ? ` · ${d.author}` : '' }}</span>
              <EntityChip v-if="d.main_entity" :id="d.main_entity" />
            </div>
            <div class="caption mono">{{ d.id }}</div>
          </div>
          <button class="btn" @click="askInChat"><MessageCircle class="ico" />Ask about this document</button>
        </div>

        <div v-if="d.superseded_by || d.status !== 'current'" class="banner tone-warning" role="status" data-testid="doc-banner">
          <AlertTriangle class="ico" />
          <span>{{ d.status_reason ?? `This document is ${d.status}.` }}</span>
          <RouterLink v-if="d.superseded_by" :to="{ path: docPath(d.superseded_by) }">Superseded by {{ basename(d.superseded_by) }}, open current</RouterLink>
        </div>

        <div class="layout">
          <article class="panel panel-pad doc">
            <div v-if="isMarkdown" ref="body" class="prose" @click="onBodyClick" @keydown.enter="onBodyClick" v-html="html" />
            <pre v-else ref="body" class="table-text" @click="onBodyClick">{{ text }}</pre>
          </article>
          <aside class="side stack">
            <section class="panel panel-pad">
              <div class="section-label">Projects</div>
              <div v-if="!d.projects.length" class="caption">Not a member of any project.</div>
              <div v-for="p in d.projects" :key="p.project_id" class="member">
                <div class="row"><ProjectChip :id="p.project_id" :origin="p.origin" :reason="p.reason" link />
                  <StatusBadge v-if="p.origin === 'excluded'" status="rejected" label="excluded" /></div>
                <div v-if="p.reason" class="caption">{{ p.reason }}</div>
                <div v-if="p.origin === 'suggested'" class="row">
                  <AuditButton label="Confirm" size="sm" variant="primary" :disabled="!session.can('project')" :disabled-reason="session.whyNot('project')"
                    title="Confirm suggested membership" reason-optional :action="r => decide(p.project_id, 'confirm', r)" />
                  <AuditButton label="Reject" size="sm" :disabled="!session.can('project')" :disabled-reason="session.whyNot('project')"
                    title="Reject suggested membership" :action="r => decide(p.project_id, 'reject', r)" />
                </div>
                <div v-else-if="p.origin !== 'excluded'">
                  <AuditButton label="Remove from project" size="sm" variant="link" :disabled="!session.can('project')" :disabled-reason="session.whyNot('project')"
                    title="Remove from project" description="Stored as an exclusion, so rules and derived memberships do not add it again." :action="r => removeFrom(p.project_id, r)" />
                </div>
              </div>
              <div class="row actions">
                <select v-model="addTo" class="select sm" aria-label="Project" data-testid="add-to-project">
                  <option value="" disabled>Add to project…</option>
                  <option v-for="pr in (projects.data.value ?? []).filter(x => !d!.projects.some(m => m.project_id === x.id && m.origin !== 'excluded'))" :key="pr.id" :value="pr.id">{{ pr.name }}</option>
                </select>
                <AuditButton label="Add" size="sm" :disabled="!addTo || !session.can('project')" :disabled-reason="session.whyNot('project')"
                  title="Add to project" :description="`Adds this document to ${addTo} as a manual member.`" :action="addToProject" />
              </div>
            </section>
            <section class="panel panel-pad">
              <div class="section-label">Extracted facts ({{ d.facts.length }})</div>
              <div v-if="!d.facts.length" class="caption">No facts extracted.</div>
              <button v-for="f in d.facts" :key="f.key + f.locator" type="button" class="fact-row" data-testid="fact-row"
                :aria-label="`${f.key} ${formatValue(f.value, f.unit)}: show in the document`" @click="jumpTo(f)">
                <span class="caption mono key">{{ f.key }}</span>
                <span class="label">{{ formatValue(f.value, f.unit) }}</span>
                <span class="caption loc"><ArrowDownToLine class="loc-ico" aria-hidden="true" />{{ f.locator ?? 'show in the document' }}</span>
              </button>
            </section>
            <FactSuggestions :doc-id="d.id" :doc-type="humanize(d.doc_type)" @locate="jumpToQuote" />
            <ClaimSuggestions v-if="d.find_claims" :doc-id="d.id" @locate="jumpToQuote" />
          </aside>
        </div>
      </template>
    </QueryState>
  </div>
</template>

<style scoped>
.ico { width: 16px; height: 16px; flex: none; }
.sub { margin: var(--space-2) 0 var(--space-1); }
.banner { display: flex; gap: var(--space-2); align-items: center; padding: var(--space-2) var(--space-3); border: 1px solid; border-radius: var(--radius-md); margin-bottom: var(--space-4); }
.layout { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: var(--space-4); align-items: start; }
@media (max-width: 1200px) { .layout { grid-template-columns: minmax(0, 1fr); } }
.doc { min-width: 0; overflow-x: auto; }
.doc .prose { font-size: var(--font-size-sm); }
.table-text { white-space: pre-wrap; font-size: var(--font-size-xs); margin: 0; }
.member { display: flex; flex-direction: column; gap: 4px; padding: var(--space-2) 0; border-bottom: 1px solid var(--border-subtle); }
.actions { margin-top: var(--space-2); }
.fact-row { display: flex; flex-direction: column; align-items: flex-start; gap: 0; width: 100%; padding: var(--space-2) 0; font: inherit; color: inherit; text-align: left; background: none; border: 0; border-bottom: 1px solid var(--border-subtle); cursor: pointer; }
.fact-row:hover .loc, .fact-row:focus-visible .loc { color: var(--text-link); }
.fact-row:focus-visible { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: 2px; }
.loc { display: inline-flex; align-items: center; gap: 4px; }
.loc-ico { width: 12px; height: 12px; }
:deep(.flash) { animation: flash 1.6s ease-out; }
@keyframes flash { 0%, 40% { outline: 3px solid var(--focus-ring); outline-offset: 2px; } 100% { outline: 3px solid transparent; outline-offset: 2px; } }
.key { word-break: break-all; }
:deep(mark.fact) { background: var(--status-success-bg); color: var(--status-success-fg); border-bottom: 1px solid var(--status-success-border); padding: 0 2px; border-radius: 2px; cursor: pointer; }
:deep(mark.suggested) { background: transparent; color: inherit; border: 1px dashed var(--status-info-border); padding: 0 2px; border-radius: 2px; }
:deep(.located) { outline: 2px solid var(--status-info-border); outline-offset: 2px; }
</style>
