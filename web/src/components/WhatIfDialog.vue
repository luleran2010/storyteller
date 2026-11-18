<script setup lang="ts">
// Run a calculation (plan 3.4): choose a module and its parameters, optionally in a project scope. The backend runs it
// (POST /api/calc/run) and stores it as its own trace. It is a what-if only when the parameters match the scenario the
// company profile declares hypothetical (calc_modules.<module>.what_if, e.g. methodology v2); otherwise it is reported.
// The note under the form says which, for the values chosen, before running.
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { get, post } from '@/api/client'
import type { TraceRow } from '@/api/types'
import { useSession } from '@/stores/session'
import { useProjects } from '@/composables/useScope'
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

async function run() {
  busy.value = true; error.value = ''
  const params: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(values)) {
    if (v === '' || (Array.isArray(v) && !v.length)) continue
    params[k] = spec.value[k]?.number ? Number(v) : v
  }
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
        <div v-if="error" class="badge tone-error err" role="alert">{{ error }}</div>
        <div class="row end">
          <button type="button" class="btn" @click="emit('close')">{{ t.common.cancel }}</button>
          <button type="submit" class="btn primary" :disabled="busy || !module">Run</button>
        </div>
      </form>
    </div>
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
</style>
