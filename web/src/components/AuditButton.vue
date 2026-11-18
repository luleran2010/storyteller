<script setup lang="ts">
// ST / AuditButton (closed · open). Every human decision is an explicit action with a mandatory reason and an audit
// entry (plan 0 rule 3, 4.3). The button opens a popover (400 px: question, ST / ReasonField, Cancel + confirm);
// `action(reason)` runs the request; errors stay in the popover.
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import ReasonField from './ReasonField.vue'
import { t } from '@/strings'

const props = withDefaults(defineProps<{
  label: string
  title?: string
  description?: string
  confirmLabel?: string
  variant?: 'primary' | 'danger' | 'default' | 'link' | 'ghost'
  size?: 'sm' | 'md'
  disabled?: boolean
  disabledReason?: string
  reasonOptional?: boolean
  /** prompt in the reason field (default: the field's own) */
  placeholder?: string
  testid?: string
  /** render as a 32 px IconButton (icon in the #icon slot, label as its accessible name) */
  iconOnly?: boolean
  action: (reason: string) => Promise<unknown>
}>(), { variant: 'default', size: 'md' })
const emit = defineEmits<{ done: [] }>()

const open = ref(false)
const pos = ref<Record<string, string>>({})
const reason = ref('')
const error = ref('')
const busy = ref(false)
const root = ref<HTMLElement>()
const pop = ref<HTMLElement>()
const field = ref<InstanceType<typeof ReasonField>>()

async function show() {
  if (open.value) { open.value = false; return }
  const r = root.value!.getBoundingClientRect()
  const W = 400
  const left = Math.max(8, Math.min(r.left, window.innerWidth - W - 8))
  pos.value = window.innerHeight - r.bottom < 300
    ? { left: `${left}px`, bottom: `${window.innerHeight - r.top + 6}px` }
    : { left: `${left}px`, top: `${r.bottom + 6}px` }
  open.value = true; reason.value = ''; error.value = ''
  await nextTick(); field.value?.focus()
}
async function submit() {
  if (!props.reasonOptional && !reason.value.trim()) { error.value = t.common.reasonRequired; return }
  busy.value = true; error.value = ''
  try {
    await props.action(reason.value.trim())
    open.value = false
    emit('done')
  } catch (e) {
    const err = e as { message?: string; detail?: unknown }
    error.value = err.message ?? String(e)
  } finally { busy.value = false }
}
function onDoc(e: MouseEvent) {
  const n = e.target as Node
  if (open.value && !root.value?.contains(n) && !pop.value?.contains(n)) open.value = false
}
onMounted(() => document.addEventListener('mousedown', onDoc))
onBeforeUnmount(() => document.removeEventListener('mousedown', onDoc))
const cls = { primary: 'primary', danger: 'danger', default: '', link: 'ghost', ghost: 'ghost' }
</script>

<template>
  <span ref="root" class="audit">
    <button v-if="iconOnly" type="button" class="icon-btn" :disabled="disabled" :aria-expanded="open" :aria-label="label"
      :title="disabled ? disabledReason : label" :data-testid="testid" @click="show"><slot name="icon" /></button>
    <button v-else type="button" class="btn" :class="[cls[variant], size === 'sm' && 'sm']" :disabled="disabled" :aria-expanded="open"
      :title="disabled ? disabledReason : undefined" :data-testid="testid" @click="show"><slot name="icon" />{{ label }}</button>
  </span>
  <Teleport to="body">
    <form v-if="open" ref="pop" class="audit-pop" :style="pos" role="dialog" :aria-label="title ?? label"
      @submit.prevent="submit" @keydown.esc="open = false">
      <div class="question">{{ title ?? label }}</div>
      <p v-if="description" class="desc">{{ description }}</p>
      <slot />
      <ReasonField ref="field" v-model="reason" :optional="reasonOptional" :error="error" :placeholder="placeholder" testid="audit-reason" />
      <div class="actions">
        <button type="button" class="btn" @click="open = false">{{ t.common.cancel }}</button>
        <button type="submit" class="btn" :class="variant === 'danger' ? 'danger' : 'primary'" :disabled="busy"
          data-testid="audit-confirm">{{ confirmLabel ?? label }}</button>
      </div>
    </form>
  </Teleport>
</template>

<style scoped>
.audit { display: inline-flex; }
.audit-pop {
  position: fixed; z-index: 160; width: 400px; padding: var(--space-4);
  display: flex; flex-direction: column; gap: var(--space-3); text-align: left; font-weight: var(--font-weight-regular);
  color: var(--text-primary); background: var(--bg-surface); border: 1px solid var(--border-default);
  border-radius: var(--radius-md); box-shadow: 0 4px 16px rgb(0 0 0 / 0.16);
}
.question { font-weight: var(--font-weight-semibold); }
.desc { margin: 0; color: var(--text-secondary); }
.actions { display: flex; justify-content: flex-end; gap: var(--space-2); }
</style>
