<script setup lang="ts">
// Run a calculation (plan 3.4): choose a module and its parameters, optionally in a project scope. The backend runs it
// (POST /api/calc/run) and stores it as its own trace. It is a what-if only when the parameters match the scenario the
// company profile declares hypothetical (calc_modules.<module>.what_if, e.g. methodology v2); otherwise it is reported.
// The note under the form says which, for the values chosen, before running. Under it, the inputs the run would use
// (POST /api/calc/check, nothing is calculated): a missing input can be requested from someone (RequestDialog), and Run
// waits until every required input has a value.
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { get, post } from '@/api/client'
import { CircleCheck, CircleAlert, CircleDashed } from 'lucide-vue-next'
import type { CalcCheck, InputCheck, TraceRow } from '@/api/types'
import { useSession } from '@/stores/session'
import { useProjects } from '@/composables/useScope'
import { formatDate, formatValue } from '@/lib/format'
import RequestDialog from '@/components/RequestDialog.vue'
import { t } from '@/strings'

const props = defineProps<{ project: string | null; module?: string; params?: Record<string, unknown> }>()
const emit = defineEmits<{ close: [] }>()
const session = useSession()
const router = useRouter()
const qc = useQueryClient()
const projects = useProjects()

const modules = computed(() => session.profile?.calc_modules ?? {})
const module = ref(props.module ?? Object.keys(modules.value)[0] ?? '')
const scope = ref(props.project ?? '')
const values = reactive<Record<string, unknown>>({})
const error = ref('')
const busy = ref(false)
const spec = computed(() => modules.value[module.value]?.params ?? {})
const entities = useQuery({ queryKey: ['entities'], queryFn: () => get<{ id: string; name: string; type: string }[]>('/entities'), staleTime: 300_000 })

watch(module, () => {
  for (const k of Object.keys(values)) delete values[k]
  for (const [k, p] of Object.entries(spec.value)) {
    const given = props.module === module.value ? props.params?.[k] : undefined
    values[k] = given ?? p.default ?? (p.list ? [] : '')
  }
}, { immediate: true })

function options(type: string) { return (entities.data.value ?? []).filter(e => e.type === type) }

// reported or what-if, as the backend will decide it (the module's declared what-if parameter values)
const whatIfSpec = computed(() => modules.value[module.value]?.what_if ?? {})
const isWhatIf = computed(() => Object.keys(whatIfSpec.value).length > 0
  && Object.entries(whatIfSpec.value).every(([k, v]) => String(values[k] ?? '') === String(v)))
const whatIfText = computed(() => Object.entries(whatIfSpec.value).map(([k, v]) => `${k} ${v}`).join(', '))
const scopeName = computed(() => (projects.data.value ?? []).find(p => p.id === scope.value)?.name ?? scope.value)

function chosenParams(): Record<string, unknown> {
  const params: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(values)) {
    if (v === '' || (Array.isArray(v) && !v.length)) continue
    params[k] = spec.value[k]?.number ? Number(v) : v
  }
  return params
}

// the input check, again whenever the module, a parameter or the scope changes
const check = ref<CalcCheck | null>(null)
const checkError = ref('')
const checking = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
let seq = 0
async function runCheck() {
  if (!module.value) { check.value = null; return }
  const mine = ++seq
  checking.value = true; checkError.value = ''
  try {
    const r = await post<CalcCheck>('/calc/check', { module: module.value, params: chosenParams(), project: scope.value || null })
    if (mine === seq) check.value = r
  } catch (e) { if (mine === seq) { check.value = null; checkError.value = (e as Error).message } }
  finally { if (mine === seq) checking.value = false }
}
watch([module, () => JSON.stringify(values), scope], () => { clearTimeout(timer); timer = setTimeout(runCheck, 250) }, { immediate: true })
onBeforeUnmount(() => clearTimeout(timer))

const missing = computed(() => check.value?.inputs.filter(i => i.status === 'missing') ?? [])
const optionalMissing = computed(() => check.value?.inputs.filter(i => i.status === 'optional_missing') ?? [])
const found = computed(() => check.value?.inputs.filter(i => i.status === 'found') ?? [])
const blocked = computed(() => !!check.value && !check.value.param_error && !check.value.ready)
const showFound = ref(false)
const shownInputs = computed(() => [...missing.value, ...optionalMissing.value, ...(showFound.value ? found.value : [])])
const STATUS: Record<string, { icon: unknown; tone: string; text: string }> = {
  found: { icon: CircleCheck, tone: 'fg-success', text: 'found' },
  missing: { icon: CircleAlert, tone: 'fg-error', text: 'missing' },
  optional_missing: { icon: CircleDashed, tone: 'fg-warning', text: 'optional, missing' },
}
const requesting = ref<InputCheck | null>(null)
function author(a: string | null | undefined) { return a ? a.split(',')[0] : '' }

async function run() {
  busy.value = true; error.value = ''
  const params = chosenParams()
  try {
    const r = await post<TraceRow & { reused: boolean }>('/calc/run', { module: module.value, params, project: scope.value || null })
    qc.invalidateQueries({ queryKey: ['calcs'] })
    emit('close')
    router.push({ name: 'calc', params: { id: r.trace_id } })
  } catch (e) { error.value = (e as Error).message } finally { busy.value = false }
}
</script>

<template>
  <Teleport to="body">
    <div class="scrim" @click.self="emit('close')">
      <form class="dialog panel" role="dialog" aria-modal="true" aria-label="Run a calculation" @submit.prevent="run">
        <h2>Run a calculation</h2>
        <p class="muted">The result is stored as its own trace. With the official parameter values it is a reported result;
          <template v-if="whatIfText"> with {{ whatIfText }} it is a what-if, which is never counted in reported totals.</template>
          <template v-else> this calculation has no what-if scenario.</template></p>
        <label class="field"><span>Module</span>
          <select v-model="module" class="select"><option v-for="(_, m) in modules" :key="m" :value="m">{{ m }}</option></select></label>
        <label v-for="(p, k) in spec" :key="k" class="field"><span>{{ k }}</span>
          <select v-if="p.choices" v-model="values[k]" class="select"><option v-for="c in p.choices" :key="String(c)" :value="c">{{ c }}</option></select>
          <select v-else-if="p.entity_type && p.list" v-model="values[k]" class="select" multiple size="5">
            <option v-for="e in options(p.entity_type)" :key="e.id" :value="e.id">{{ e.id }} · {{ e.name }}</option></select>
          <select v-else-if="p.entity_type" v-model="values[k]" class="select"><option value="">—</option>
            <option v-for="e in options(p.entity_type)" :key="e.id" :value="e.id">{{ e.id }} · {{ e.name }}</option></select>
          <input v-else v-model="values[k]" class="input" :type="p.number ? 'number' : 'text'">
        </label>
        <label class="field"><span>Project scope</span>
          <select v-model="scope" class="select"><option value="">{{ t.scope.company }}</option>
            <option v-for="p in projects.data.value ?? []" :key="p.id" :value="p.id">{{ p.name }}</option></select></label>
        <p class="kind" :class="isWhatIf ? 'k-whatif' : 'k-reported'" role="status" data-testid="run-kind">
          <strong>{{ isWhatIf ? 'What-if' : 'Reported' }}</strong>:
          <template v-if="isWhatIf">{{ whatIfText }} is declared hypothetical. Every value is labelled what-if and stays out of reported totals.</template>
          <template v-else-if="scope">a reported result in the scope of {{ scopeName }}, with its project assumptions. Kept apart from company-level figures.</template>
          <template v-else>a company-level reported result. Reported figures and totals can use it.</template>
        </p>
        <section class="inputs" aria-label="Inputs" data-testid="input-check" :aria-busy="checking">
          <div class="inputs-head">
            <span class="section-label">Inputs</span>
            <span v-if="check && !check.param_error" class="caption" data-testid="input-summary">
              {{ found.length }} of {{ check.inputs.length }} found<template v-if="missing.length"> · {{ missing.length }} missing</template><template v-if="optionalMissing.length"> · {{ optionalMissing.length }} optional missing</template></span>
            <span class="spacer" />
            <button v-if="found.length" type="button" class="btn link sm" @click="showFound = !showFound">{{ showFound ? 'Hide found inputs' : 'Show found inputs' }}</button>
          </div>
          <p v-if="checkError" class="caption fg-error">{{ checkError }}</p>
          <p v-else-if="check?.param_error" class="caption" data-testid="param-error">Choose the parameters to check the inputs: {{ check.param_error }}</p>
          <p v-else-if="check && !missing.length && !optionalMissing.length && !showFound" class="caption">Every input has a value.</p>
          <ul v-if="check && !check.param_error && shownInputs.length" class="input-list">
            <li v-for="i in shownInputs" :key="i.name" :data-status="i.status" data-testid="input-row">
              <component :is="STATUS[i.status].icon" class="ico" :class="STATUS[i.status].tone" aria-hidden="true" />
              <div class="in-body">
                <div class="in-line"><span class="label">{{ i.label }}</span>
                  <span class="caption" :class="STATUS[i.status].tone">{{ STATUS[i.status].text }}</span></div>
                <div v-if="i.status === 'found'" class="caption">
                  {{ i.count > 1 ? `${i.count} values` : formatValue(i.value, i.unit) }}<template v-if="i.project_value"> · project assumption</template>
                  <template v-for="s in i.sources.slice(0, 2)" :key="s.doc_id"> · <RouterLink :to="{ name: 'document', params: { id: s.doc_id } }" @click="emit('close')">{{ s.title || s.doc_id }}</RouterLink><template v-if="author(s.author)"> ({{ author(s.author) }})</template></template>
                </div>
                <template v-else>
                  <div v-if="i.doc_types?.length" class="caption">Usually stated in: {{ i.doc_types.map(d => d.doc_id ? `${d.label} (${d.doc_title ?? d.doc_id}, does not state it)` : d.label).join(' · ') }}</div>
                  <div v-for="q in i.requests" :key="q.id" class="caption asked" data-testid="open-request">
                    Asked {{ q.recipient_name }} on {{ formatDate(q.created_at) }}<template v-if="q.due_date">, needed by {{ formatDate(q.due_date) }}</template></div>
                </template>
              </div>
              <button v-if="i.status !== 'found'" type="button" class="btn sm" data-testid="request-btn" @click="requesting = i">
                {{ i.requests?.length ? 'Ask someone else…' : 'Request…' }}</button>
            </li>
          </ul>
        </section>
        <p v-if="blocked" class="caption fg-error" role="status" data-testid="run-blocked">Run is possible once every required input has a value. Request the missing ones, or enter a value on the Facts page.</p>
        <div v-if="error" class="badge tone-error err" role="alert">{{ error }}</div>
        <div class="row end">
          <button type="button" class="btn" @click="emit('close')">{{ t.common.cancel }}</button>
          <button type="submit" class="btn primary" :disabled="busy || !module || blocked">Run</button>
        </div>
      </form>
    </div>
    <RequestDialog v-if="requesting" :input="requesting" :module="module" :params="chosenParams()" :project="scope || null"
      :project-name="scopeName" @close="requesting = null" @created="runCheck(); qc.invalidateQueries({ queryKey: ['requests'] })" />
  </Teleport>
</template>

<style scoped>
.scrim { position: fixed; inset: 0; z-index: 150; display: grid; place-items: center; background: rgb(0 0 0 / 0.4); }
.dialog { width: min(var(--size-dialog), 92vw); max-height: 90vh; overflow: auto; padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-3); }
select[multiple] { height: auto; padding: var(--space-1); }
.end { justify-content: flex-end; }
.err { height: auto; padding: var(--space-2); white-space: normal; }
.kind { margin: 0; padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); border: 1px solid; font-size: var(--font-size-sm); }
.k-reported { background: var(--status-neutral-bg); border-color: var(--status-neutral-border); }
.k-whatif { background: var(--status-purple-bg); border-color: var(--status-purple-border); }
.inputs { display: flex; flex-direction: column; gap: var(--space-2); }
.inputs-head { display: flex; align-items: center; gap: var(--space-2); }
.input-list { list-style: none; margin: 0; padding: 0; border: 1px solid var(--border-subtle); border-radius: var(--radius-sm); max-height: 260px; overflow-y: auto; }
.input-list li { display: flex; align-items: flex-start; gap: var(--space-2); padding: var(--space-2) var(--space-3); border-bottom: 1px solid var(--border-subtle); }
.input-list li:last-child { border-bottom: 0; }
.in-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.in-line { display: flex; align-items: baseline; gap: var(--space-2); flex-wrap: wrap; }
.ico { width: 16px; height: 16px; flex: none; margin-top: 2px; }
.asked { color: var(--text-secondary); }
.fg-error { color: var(--status-error-fg); }
.fg-warning { color: var(--status-warning-fg); }
.fg-success { color: var(--status-success-fg); }
</style>
