<script setup lang="ts">
// Ask someone for a missing input (data requests): an app user, a person or organisation from the documents
// (suggested ones first, with why), or a typed name. The request is stored (POST /api/requests) and closes itself when
// the value arrives (a manual value, or a new document and re-ingest). Storyteller sends nothing: for someone without a
// login the dialog ends with the message to copy and send.
import { computed, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Copy, Check } from 'lucide-vue-next'
import { get, post } from '@/api/client'
import type { DataRequest, Entity, InputCheck, User } from '@/api/types'
import { useSession } from '@/stores/session'
import { t } from '@/strings'

const props = defineProps<{ input: InputCheck; module: string; params: Record<string, unknown>; project: string | null; projectName?: string }>()
const emit = defineEmits<{ close: []; created: [DataRequest] }>()
const session = useSession()

const users = useQuery({ queryKey: ['demo-users'], queryFn: () => get<User[]>('/auth/users'), staleTime: Infinity })
const entities = useQuery({ queryKey: ['entities'], queryFn: () => get<Entity[]>('/entities'), staleTime: 300_000 })
const GROUPS: [string, string][] = [['person', 'People in the documents'], ['supplier', 'Suppliers'], ['customer', 'Customers']]
const byType = (type: string) => (entities.data.value ?? []).filter(e => e.type === type)

// the choice: 'user:<id>' | 'entity:<id>' | 'text'
const first = props.input.recipients?.[0]
const choice = ref(first ? `entity:${first.id}` : '')
const typed = ref('')
const due = ref('')
const error = ref('')
const busy = ref(false)
const created = ref<DataRequest | null>(null)
const copied = ref(false)

function pick(c: string) { choice.value = c; if (c !== 'text') typed.value = '' }
function onTyped() { if (typed.value.trim()) choice.value = 'text' }

const recipient = computed(() => {
  const c = choice.value
  if (c === 'text') return { kind: 'text' as const, id: null, name: typed.value.trim(), user: null }
  if (c.startsWith('user:')) {
    const u = users.data.value?.find(x => x.id === c.slice(5))
    return u ? { kind: 'user' as const, id: u.id, name: u.name, user: u } : null
  }
  if (c.startsWith('entity:')) {
    const id = c.slice(7)
    const e = entities.data.value?.find(x => x.id === id)
    const name = e?.name || props.input.recipients?.find(r => r.id === id)?.name || id
    return { kind: 'entity' as const, id, name, user: users.data.value?.find(u => u.person === id) ?? null }
  }
  return null
})

const scopeText = computed(() => props.project ? ` in the scope of ${props.projectName ?? props.project}` : '')
// the document to mention: the chosen person's own document that lacks the value, else the usual kind of source
const docHint = computed(() => {
  const own = recipient.value?.kind === 'entity' ? props.input.recipients?.find(r => r.id === recipient.value!.id) : undefined
  if (own?.doc_id) return ` Your "${own.doc_title ?? own.doc_id}" does not state it.`
  const d = props.input.doc_types?.[0]
  if (!d) return ''
  return d.doc_id ? ` Our copy of "${d.doc_title ?? d.doc_id}" does not state it.` : ` We would usually take it from a ${d.label.toLowerCase()}.`
})
const draft = computed(() => `Could you provide the ${props.input.label} for ${session.profile?.reporting_year ?? 'the reporting year'}? `
  + `It is needed for the ${props.module} calculation${scopeText.value}.${docHint.value}`)
const message = ref(draft.value)
const edited = ref(false)
watch(draft, d => { if (!edited.value) message.value = d })

const ready = computed(() => !!recipient.value && !!recipient.value.name && !busy.value)

async function save() {
  if (!recipient.value) return
  busy.value = true; error.value = ''
  try {
    const r = await post<DataRequest>('/requests', {
      fact_key: props.input.fact_key, project: props.project, module: props.module, params: props.params,
      recipient_kind: recipient.value.kind, recipient_id: recipient.value.id, recipient_name: recipient.value.name,
      message: message.value, due_date: due.value || null,
    })
    created.value = r
    emit('created', r)
  } catch (e) { error.value = (e as Error).message } finally { busy.value = false }
}

const copyText = computed(() => `${message.value}${due.value ? `\n\nWe would need it by ${due.value}.` : ''}`)
async function copy() {
  try { await navigator.clipboard.writeText(copyText.value); copied.value = true } catch { copied.value = false }
}
</script>

<template>
  <Teleport to="body">
    <div class="scrim req-scrim" @click.self="emit('close')">
      <form class="dialog panel" role="dialog" aria-modal="true" aria-label="Request a missing value" @submit.prevent="save">
        <h2>Request a value</h2>
        <p class="muted"><strong>{{ input.label }}</strong> <code class="mono">{{ input.fact_key }}</code></p>

        <template v-if="!created">
          <div v-if="input.recipients?.length" class="stack">
            <span class="section-label">Suggested</span>
            <button v-for="r in input.recipients" :key="r.id" type="button" class="sugg" :aria-pressed="choice === `entity:${r.id}`"
              data-testid="request-suggestion" @click="pick(`entity:${r.id}`)">
              <span class="label">{{ r.name }}<span v-if="r.user" class="caption"> · app user {{ users.data.value?.find(u => u.id === r.user)?.name ?? r.user }}</span></span>
              <span class="caption">{{ r.why }}</span>
            </button>
          </div>
          <p v-else class="caption">No one is suggested: no document of the kinds that state this value names an author.
            <template v-if="input.doc_types?.length">It would usually come from: {{ input.doc_types.map(d => d.label).join(', ') }}.</template></p>

          <label class="field"><span>Or choose</span>
            <select class="select" :value="choice.startsWith('user:') || (choice.startsWith('entity:') && !input.recipients?.some(r => choice === `entity:${r.id}`)) ? choice : ''"
              aria-label="Recipient" @change="pick(($event.target as HTMLSelectElement).value)">
              <option value="">—</option>
              <optgroup label="App users"><option v-for="u in users.data.value ?? []" :key="u.id" :value="`user:${u.id}`">{{ u.name }}</option></optgroup>
              <optgroup v-for="[type, label] in GROUPS" :key="type" :label="label">
                <option v-for="e in byType(type)" :key="e.id" :value="`entity:${e.id}`">{{ e.name || e.id }}</option></optgroup>
            </select></label>
          <label class="field"><span>Or type a name</span>
            <input v-model="typed" class="input" placeholder="e.g. Fleet operations, NordShip AS" data-testid="request-typed" @input="onTyped"></label>
          <label class="field"><span>Message</span><textarea v-model="message" class="textarea" rows="4" @input="edited = true" /></label>
          <label class="field"><span>Needed by (optional)</span><input v-model="due" class="input" type="date"></label>
          <p v-if="recipient" class="caption" role="status">
            <template v-if="recipient.kind === 'user' || recipient.user">{{ recipient.user?.name }} will see it under Requests → Asked of me.</template>
            <template v-else>{{ recipient.name || 'They' }} cannot see Storyteller: after saving, copy the message and send it yourself.</template>
          </p>
          <div v-if="error" class="badge tone-error err" role="alert">{{ error }}</div>
          <div class="row end">
            <button type="button" class="btn" @click="emit('close')">{{ t.common.cancel }}</button>
            <button type="submit" class="btn primary" :disabled="!ready" data-testid="request-save">Save request</button>
          </div>
        </template>

        <template v-else>
          <p class="badge tone-success done" role="status">Request saved. It closes by itself when the value arrives.</p>
          <template v-if="recipient && !(recipient.kind === 'user' || recipient.user)">
            <p class="caption">Storyteller does not send messages. Send this to {{ created.recipient_name }} yourself:</p>
            <pre class="msg" data-testid="request-message">{{ copyText }}</pre>
          </template>
          <p v-else class="caption">{{ recipient?.user?.name }} sees it under Requests → Asked of me.</p>
          <div class="row end">
            <button v-if="recipient && !(recipient.kind === 'user' || recipient.user)" type="button" class="btn" @click="copy">
              <component :is="copied ? Check : Copy" class="ico" />{{ copied ? 'Copied' : 'Copy message' }}</button>
            <button type="button" class="btn primary" @click="emit('close')">{{ t.common.close }}</button>
          </div>
        </template>
      </form>
    </div>
  </Teleport>
</template>

<style scoped>
.req-scrim { position: fixed; inset: 0; z-index: 160; display: grid; place-items: center; background: rgb(0 0 0 / 0.4); }
.dialog { width: min(var(--size-dialog), 92vw); max-height: 90vh; overflow: auto; padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-3); }
.sugg { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; width: 100%; padding: var(--space-2) var(--space-3); text-align: left; font: inherit; color: inherit;
  background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-sm); cursor: pointer; }
.sugg:hover { background: var(--bg-muted); }
.sugg[aria-pressed='true'] { background: var(--bg-selected); border-color: var(--action-primary); }
.end { justify-content: flex-end; }
.err, .done { height: auto; padding: var(--space-2); white-space: normal; }
.msg { margin: 0; padding: var(--space-3); white-space: pre-wrap; font: inherit; background: var(--bg-muted); border-radius: var(--radius-sm); }
.ico { width: 16px; height: 16px; }
</style>
