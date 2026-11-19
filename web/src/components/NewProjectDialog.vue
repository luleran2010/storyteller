<script setup lang="ts">
// Create project (plan 3.8): name, id, kind (the profile's kinds or a new one), period, aliases and the initial
// membership rules (paths, entities, shared document types), with a live preview of the members the rules give
// (POST /api/projects/preview, nothing stored). Saving (POST /api/projects) adds the project to the company profile
// (projects.yaml) and the catalog with its members; assumption sources take effect at the next ingest.
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { get, post } from '@/api/client'
import type { Entity, ProjectDetail, ProjectPreview } from '@/api/types'
import { useSession } from '@/stores/session'
import { useProjects } from '@/composables/useScope'
import { basename } from '@/lib/format'
import { t } from '@/strings'

const emit = defineEmits<{ close: []; created: [ProjectDetail] }>()
const session = useSession()
const qc = useQueryClient()
const projects = useProjects()
const entities = useQuery({ queryKey: ['entities'], queryFn: () => get<Entity[]>('/entities'), staleTime: 300_000 })

const form = reactive({ name: '', id: '', kind: '', from: '', to: '', aliases: '', paths: '' })
const idEdited = ref(false)
const picked = ref<{ id: string; link: 'any' | 'main' }[]>([])
const docTypes = ref<string[]>([])
const sources = ref<string[]>([])
const entityFilter = ref('')
const error = ref('')
const busy = ref(false)

const kinds = computed(() => [...new Set([...(session.profile?.project_kinds ?? []),
  ...(projects.data.value ?? []).map(p => p.kind).filter((k): k is string => !!k)])].sort())
const types = computed(() => session.profile?.doc_types ?? [])
const taken = computed(() => new Set((projects.data.value ?? []).map(p => p.id.toLowerCase())))

// an id from the name: "Tender T4: BalticGrid power plant" -> T4, "Annual report 2026" -> AR2026
function suggestId(name: string): string {
  const code = /\b([A-Z]{1,4}\d{1,4})\b/.exec(name)?.[1]
  if (code) return code
  const words = name.match(/[A-Za-z0-9]+/g) ?? []
  const s = words.map(w => (/^\d+$/.test(w) ? w : w[0].toUpperCase())).join('').slice(0, 12)
  return /^[A-Za-z]/.test(s) ? s : s ? `P${s}` : ''
}
watch(() => form.name, n => { if (!idEdited.value) form.id = suggestId(n) })

const ENTITY_TYPES = ['customer', 'product', 'supplier', 'vessel', 'facility', 'segment']
const choosable = computed(() => {
  const f = entityFilter.value.trim().toLowerCase()
  return (entities.data.value ?? []).filter(e => ENTITY_TYPES.includes(e.type) && !picked.value.some(p => p.id === e.id)
    && (!f || `${e.id} ${e.name} ${e.type}`.toLowerCase().includes(f))).slice(0, 40)
})
const entityName = (id: string) => entities.data.value?.find(e => e.id === id)?.name ?? id
function addEntity(id: string) { if (id) picked.value.push({ id, link: 'any' }); entityFilter.value = '' }

const body = computed(() => ({
  id: form.id.trim(), name: form.name.trim(), kind: form.kind.trim() || null,
  aliases: form.aliases.split(',').map(s => s.trim()).filter(Boolean),
  period: { from: form.from || null, to: form.to || null },
  rules: { paths: form.paths.split('\n').map(s => s.trim()).filter(Boolean), entities: picked.value, doc_types: docTypes.value },
  assumption_sources: sources.value,
}))

// live preview of the rule members
const pv = ref<ProjectPreview | null>(null)
const pvError = ref('')
let timer: ReturnType<typeof setTimeout> | undefined
let seq = 0
async function refresh() {
  const mine = ++seq
  try {
    const r = await post<ProjectPreview>('/projects/preview', body.value)
    if (mine === seq) { pv.value = r; pvError.value = '' }
  } catch (e) { if (mine === seq) { pv.value = null; pvError.value = (e as Error).message } }
}
// hidden with the preview section: no preview requests while it is not shown
// watch(() => JSON.stringify(body.value.rules), () => { clearTimeout(timer); timer = setTimeout(refresh, 300) }, { immediate: true })
void refresh
onBeforeUnmount(() => clearTimeout(timer))
const showAll = ref(false)

const idProblem = computed(() => {
  const id = form.id.trim()
  if (!id) return ''
  if (!/^[A-Za-z][A-Za-z0-9_-]{0,31}$/.test(id)) return 'A letter, then letters, digits, - or _ (at most 32).'
  if (taken.value.has(id.toLowerCase())) return `There is already a project ${id}.`
  return ''
})
const ready = computed(() => !!form.name.trim() && !!form.id.trim() && !idProblem.value && !busy.value && session.can('project'))

async function save() {
  busy.value = true; error.value = ''
  try {
    const p = await post<ProjectDetail>('/projects', body.value)
    qc.invalidateQueries({ queryKey: ['projects'] })
    qc.invalidateQueries({ queryKey: ['profile'] })
    emit('created', p)
  } catch (e) { error.value = (e as Error).message } finally { busy.value = false }
}
</script>

<template>
  <Teleport to="body">
    <div class="scrim np-scrim" @click.self="emit('close')">
      <form class="dialog panel" role="dialog" aria-modal="true" aria-label="New project" @submit.prevent="save">
        <h2>New project</h2>
        <p class="muted">A project groups documents, entities, facts and calculations. It is added to the company profile
          (projects.yaml), so a re-ingest keeps it; members come from the rules below, and you can add or remove members later.</p>

        <div class="two">
          <label class="field grow"><span>Name</span>
            <input v-model="form.name" class="input" required placeholder="e.g. Tender T4: BalticGrid power plant" data-testid="np-name"></label>
          <label class="field id"><span>Id</span>
            <input v-model="form.id" class="input mono" placeholder="T4" data-testid="np-id" @input="idEdited = true"></label>
        </div>
        <p v-if="idProblem" class="caption fg-error" role="alert">{{ idProblem }}</p>
        <div class="two">
          <label class="field grow"><span>Kind</span>
            <input v-model="form.kind" class="input" list="np-kinds" placeholder="tender, reporting, … or a new kind" data-testid="np-kind">
            <datalist id="np-kinds"><option v-for="k in kinds" :key="k" :value="k" /></datalist></label>
          <label class="field"><span>From</span><input v-model="form.from" class="input" type="date" aria-label="Period from"></label>
          <label class="field"><span>To</span><input v-model="form.to" class="input" type="date" aria-label="Period to"></label>
        </div>
        <label class="field"><span>Also known as (comma-separated, optional)</span>
          <input v-model="form.aliases" class="input" placeholder="BalticGrid tender, T4 tender"></label>

        <span class="section-label">Membership rules</span>
        <div class="field"><span>Entities (optional): the entity and the documents linked to it</span>
          <ul v-if="picked.length" class="picked" data-testid="np-entities">
            <li v-for="(p, i) in picked" :key="p.id">
              <span class="label">{{ entityName(p.id) }}</span> <code class="caption">{{ p.id }}</code>
              <select v-model="p.link" class="select sm" :aria-label="`Documents of ${p.id}`">
                <option value="any">documents about it or mentioning it</option>
                <option value="main">only documents mainly about it</option></select>
              <button type="button" class="btn sm ghost" :aria-label="`Remove ${p.id}`" @click="picked.splice(i, 1)">Remove</button>
            </li>
          </ul>
          <div class="row">
            <input v-model="entityFilter" class="input grow" placeholder="Filter customers, products, suppliers, vessels…" aria-label="Filter entities">
            <select class="select grow" aria-label="Add entity" data-testid="np-add-entity" @change="addEntity(($event.target as HTMLSelectElement).value); ($event.target as HTMLSelectElement).value = ''">
              <option value="">Add an entity…</option>
              <option v-for="e in choosable" :key="e.id" :value="e.id">{{ e.name || e.id }} · {{ e.type }} · {{ e.id }}</option></select>
          </div>
        </div>
        <!-- hidden: path globs (optional; the API still accepts them, the dialog sends none)
        <label class="field"><span>Paths: corpus folders or files, one glob per line ('*' within a folder, '**' any depth)</span>
          <textarea v-model="form.paths" class="textarea mono" rows="2" placeholder="sales/*BalticGrid*&#10;meetings/*BalticGrid*" data-testid="np-paths" /></label> -->
        <!-- hidden: shared document types and assumption sources (the API still accepts both; the dialog sends none)
        <fieldset class="types"><legend class="field-label">Shared document types: every current document of the type</legend>
          <label v-for="d in types" :key="d.id" class="check"><input v-model="docTypes" type="checkbox" :value="d.id">{{ d.label }}</label>
        </fieldset>
        <details class="more" :open="sources.length > 0">
          <summary class="field-label">Assumption sources{{ sources.length ? ` · ${sources.length}` : '' }}: documents whose assumptions become project assumptions</summary>
          <fieldset class="types"><legend class="sr-only">Assumption sources</legend>
            <label v-for="d in types" :key="d.id" class="check"><input v-model="sources" type="checkbox" :value="d.id">{{ d.label }}</label>
          </fieldset>
          <p class="caption">Takes effect at the next ingest, when facts are split between company level and projects.</p>
        </details> -->

        <!-- hidden: the members preview (POST /api/projects/preview still works)
        <section class="preview" aria-label="Preview" data-testid="np-preview">
          <template v-if="pv">
            <div class="label">{{ pv.documents.length }} document{{ pv.documents.length === 1 ? '' : 's' }} · {{ pv.entities.length }} entit{{ pv.entities.length === 1 ? 'y' : 'ies' }} would be members</div>
            <ul v-if="pv.documents.length" class="pv-list">
              <li v-for="d in (showAll ? pv.documents : pv.documents.slice(0, 6))" :key="d.id" class="caption"><span class="mono">{{ basename(d.id) }}</span> · {{ d.reason }}</li>
            </ul>
            <button v-if="pv.documents.length > 6" type="button" class="btn link sm" @click="showAll = !showAll">{{ showAll ? 'Show fewer' : `Show all ${pv.documents.length}` }}</button>
            <p v-if="!pv.documents.length && !pv.entities.length" class="caption">No rules yet: the project starts empty, and members can be added on its Members tab.</p>
          </template>
          <p v-else-if="pvError" class="caption fg-error">{{ pvError }}</p>
        </section> -->

        <div v-if="error" class="badge tone-error err" role="alert">{{ error }}</div>
        <div class="row end">
          <button type="button" class="btn" @click="emit('close')">{{ t.common.cancel }}</button>
          <button type="submit" class="btn primary" :disabled="!ready" data-testid="np-create">{{ busy ? 'Creating…' : 'Create project' }}</button>
        </div>
      </form>
    </div>
  </Teleport>
</template>

<style scoped>
.np-scrim { position: fixed; inset: 0; z-index: 150; display: grid; place-items: center; background: rgb(0 0 0 / 0.4); }
.dialog { width: min(720px, 94vw); max-height: 92vh; overflow: auto; padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-3); }
.two { display: flex; gap: var(--space-3); flex-wrap: wrap; align-items: flex-end; }
.grow { flex: 1; min-width: 180px; }
.id { width: 140px; }
.row { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.end { justify-content: flex-end; }
.picked { list-style: none; margin: 0 0 var(--space-2); padding: 0; display: flex; flex-direction: column; gap: var(--space-1); }
.picked li { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
.picked .select { width: auto; }
.types { border: 0; padding: 0; margin: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: var(--space-1) var(--space-3); }
.types legend { padding: 0; margin-bottom: var(--space-1); grid-column: 1 / -1; }
.more { display: flex; flex-direction: column; gap: var(--space-2); }
.more summary { cursor: pointer; }
.more .types { margin-top: var(--space-2); }
.check { display: inline-flex; align-items: center; gap: 6px; font-size: var(--font-size-sm); }
.preview { padding: var(--space-3); background: var(--bg-muted); border-radius: var(--radius-sm); display: flex; flex-direction: column; gap: var(--space-1); }
.pv-list { margin: 0; padding-left: var(--space-4); }
.err { height: auto; padding: var(--space-2); white-space: normal; }
.fg-error { color: var(--status-error-fg); }
</style>
