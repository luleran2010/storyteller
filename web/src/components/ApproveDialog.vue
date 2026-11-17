<script setup lang="ts">
// Soft approval gate (plan 3.5 step 4, S6c/S6d): ST / Dialog "Approve with N open sentence flag(s)". Each open flag
// shows its check, the sentence with its citation chips and the message, and needs an override reason
// (ST / ReasonField). Approval is recorded with the overrides in the audit log; the API answers 409 listing any flag
// that lacks one.
import { computed, reactive, ref } from 'vue'
import { Flag, ShieldCheck } from 'lucide-vue-next'
import { ApiError, post } from '@/api/client'
import type { Flag as FlagT, Narrative } from '@/api/types'
import { narrativeReport } from '@/lib/narrativeCitations'
import { useSession } from '@/stores/session'
import StDialog from './StDialog.vue'
import ReasonField from './ReasonField.vue'
import CitedText from './CitedText.vue'
import { t } from '@/strings'

const props = defineProps<{ narrative: Narrative }>()
const emit = defineEmits<{ close: []; approved: [Narrative] }>()
const session = useSession()

const done = computed(() => new Set((props.narrative.overrides ?? []).map(o => o.flag_id)))
const open = computed(() => (props.narrative.consistency?.flags ?? []).filter(f => !f.override && !done.value.has(f.id)))
const reasons = reactive<Record<string, string>>({})
const error = ref('')
const blockedIds = ref<string[]>([])
const busy = ref(false)
const filled = computed(() => open.value.every(f => (reasons[f.id] ?? '').trim()))
const title = computed(() => (open.value.length
  ? `Approve with ${open.value.length} open sentence flag${open.value.length === 1 ? '' : 's'}` : 'Approve narrative'))

/** the flagged sentence with its citation chips (the stored citations matched to the markers in the slice) */
function sentence(f: FlagT) {
  const text = (props.narrative.text ?? '').slice(f.start, f.end)
  return { text, citations: narrativeReport(text, props.narrative.citations) }
}

async function approve() {
  busy.value = true; error.value = ''; blockedIds.value = []
  try {
    const n = await post<Narrative>(`/narratives/${props.narrative.id}/approve`, {
      consistency_overrides: open.value.map(f => ({ flag_id: f.id, reason: (reasons[f.id] ?? '').trim() })),
    })
    emit('approved', n)
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) {
      const flags = ((e.detail as { open_flags?: FlagT[] })?.open_flags ?? [])
      blockedIds.value = flags.map(f => f.id)
      error.value = `${flags.length} flag(s) still need an override reason.`
    } else error.value = (e as Error).message
  } finally { busy.value = false }
}
</script>

<template>
  <StDialog :title="title" testid="approve-dialog" @close="emit('close')" @submit="approve">
    <p v-if="!open.length" class="intro">No open sentence flags. Approval freezes the text together with the calculations it cites and its consistency report.</p>
    <template v-else>
      <p class="intro">This narrative still has {{ open.length === 1 ? 'a sentence flag' : `${open.length} sentence flags` }} after the repair round.
        Give an override reason for each flag. The approval and the reasons are stored in the audit log with your name.</p>
      <template v-for="f in open" :key="f.id">
        <div class="flag" :class="{ missing: blockedIds.includes(f.id) }">
          <div class="flag-head"><Flag class="ico" aria-hidden="true" />{{ f.check }} · {{ (t.checks[f.check] ?? 'sentence check').toLowerCase() }}</div>
          <CitedText class="sentence" v-bind="sentence(f)" from="approval" />
          <div class="msg">{{ f.message }}</div>
        </div>
        <ReasonField v-model="reasons[f.id]" :label="`Override reason for ${f.check}`"
          :testid="`override-${f.id}`" :error="blockedIds.includes(f.id) ? t.common.reasonRequired : undefined" />
      </template>
      <div v-if="filled" class="audit-note"><ShieldCheck class="ico" aria-hidden="true" />
        Recorded in the audit log: {{ session.user?.name }} · approval · override {{ open.map(f => f.check).join(', ') }} with {{ open.length === 1 ? 'this reason' : 'these reasons' }}.</div>
    </template>
    <div v-if="error" class="err" role="alert">{{ error }}</div>
    <template #footer>
      <button type="button" class="btn" @click="emit('close')">{{ t.common.cancel }}</button>
      <button type="submit" class="btn primary" :disabled="busy || !filled" data-testid="confirm-approve">
        {{ open.length ? `Approve with ${open.length} override${open.length === 1 ? '' : 's'}` : 'Approve' }}</button>
    </template>
  </StDialog>
</template>

<style scoped>
.intro { margin: 0; }
.ico { width: 16px; height: 16px; flex: none; }
/* flag: box with flag head, the sentence with chips, the message */
.flag { display: flex; flex-direction: column; gap: var(--space-2); padding: 10px var(--space-3); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); color: var(--text-primary); }
.flag.missing { border-color: var(--status-error-border); }
.flag-head { display: flex; align-items: center; gap: 6px; font-weight: var(--font-weight-semibold); color: var(--status-warning-fg); }
.sentence { font-size: var(--font-size-sm); line-height: 1.85; }
.msg { font-size: var(--font-size-xs); color: var(--text-tertiary); }
.audit-note { display: flex; align-items: center; gap: 6px; font-size: var(--font-size-xs); color: var(--text-tertiary); }
.audit-note .ico { width: 14px; height: 14px; }
.err { padding: var(--space-2) var(--space-3); border: 1px solid var(--status-error-border); background: var(--status-error-bg); color: var(--status-error-fg); border-radius: var(--radius-sm); }
</style>
