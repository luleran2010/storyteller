<script setup lang="ts">
// Soft approval gate (plan 3.5 step 4): if sentence flags remain, each one needs an override reason. Approval is
// recorded with the overrides in the audit log; the API answers 409 listing any flag that lacks one.
import { computed, reactive, ref } from 'vue'
import { ApiError, post } from '@/api/client'
import type { Flag, Narrative } from '@/api/types'
import { t } from '@/strings'

const props = defineProps<{ narrative: Narrative }>()
const emit = defineEmits<{ close: []; approved: [Narrative] }>()

const done = computed(() => new Set((props.narrative.overrides ?? []).map(o => o.flag_id)))
const open = computed(() => (props.narrative.consistency?.flags ?? []).filter(f => !f.override && !done.value.has(f.id)))
const reasons = reactive<Record<string, string>>({})
const error = ref('')
const blockedIds = ref<string[]>([])
const busy = ref(false)

function sentence(f: Flag) {
  const text = props.narrative.text ?? ''
  return text.slice(f.start, f.end).replace(/\{\{[^}]+\}\}|\[[^\]\n]+\]/g, '').replace(/\s+([.,;:])/g, '$1').trim()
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
      const flags = ((e.detail as { open_flags?: Flag[] })?.open_flags ?? [])
      blockedIds.value = flags.map(f => f.id)
      error.value = `${flags.length} flag(s) still need an override reason.`
    } else error.value = (e as Error).message
  } finally { busy.value = false }
}
</script>

<template>
  <Teleport to="body">
    <div class="scrim" @click.self="emit('close')">
      <form class="dialog panel" role="dialog" aria-modal="true" aria-label="Approve narrative" data-testid="approve-dialog" @submit.prevent="approve">
        <h2>Approve narrative</h2>
        <p v-if="!open.length" class="muted">No open sentence flags. Approval freezes the text together with the calculations it cites and its consistency report.</p>
        <template v-else>
          <p class="muted">{{ open.length }} sentence flag(s) remain after the repair round. Approve only if the sentence is right as written; give a reason for each override. The reasons are recorded in the audit log and in the review export.</p>
          <div v-for="f in open" :key="f.id" class="flag" :class="{ missing: blockedIds.includes(f.id) }">
            <div class="label">{{ f.check }} · {{ t.checks[f.check] ?? 'Sentence check' }}</div>
            <blockquote>{{ sentence(f) }}</blockquote>
            <div class="caption msg">{{ f.message }}</div>
            <label class="field"><span>Override reason *</span>
              <textarea v-model="reasons[f.id]" class="textarea" rows="2" :data-testid="`override-${f.id}`" /></label>
          </div>
        </template>
        <div v-if="error" class="badge tone-error err" role="alert">{{ error }}</div>
        <div class="row end">
          <button type="button" class="btn" @click="emit('close')">{{ t.common.cancel }}</button>
          <button type="submit" class="btn primary" :disabled="busy" data-testid="confirm-approve">{{ open.length ? 'Override flags and approve' : 'Approve' }}</button>
        </div>
      </form>
    </div>
  </Teleport>
</template>

<style scoped>
.scrim { position: fixed; inset: 0; z-index: 150; display: grid; place-items: center; background: rgb(0 0 0 / 0.4); }
.dialog { width: min(680px, 94vw); max-height: 90vh; overflow: auto; padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-3); }
.flag { border: 1px solid var(--status-warning-border); background: var(--status-warning-bg); border-radius: var(--radius-md); padding: var(--space-3); display: flex; flex-direction: column; gap: var(--space-2); }
.flag.missing { border-color: var(--status-error-border); background: var(--status-error-bg); }
blockquote { margin: 0; padding-left: var(--space-3); border-left: 3px solid var(--status-warning-fg); background: var(--bg-surface); padding: var(--space-2) var(--space-3); }
.msg { color: var(--text-secondary); }
.end { justify-content: flex-end; }
.err { height: auto; padding: var(--space-2); white-space: normal; }
</style>
