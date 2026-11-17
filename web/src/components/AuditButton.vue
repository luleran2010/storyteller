<script setup lang="ts">
// Every human decision is an explicit action with a mandatory reason and an audit entry (plan 0 rule 3, 4.3).
// The button opens a dialog; `action(reason)` runs the request; errors stay in the dialog.
import { nextTick, ref } from 'vue'
import { t } from '@/strings'

const props = withDefaults(defineProps<{
  label: string
  title?: string
  description?: string
  confirmLabel?: string
  variant?: 'primary' | 'danger' | 'default' | 'link'
  size?: 'sm' | 'md'
  disabled?: boolean
  disabledReason?: string
  reasonOptional?: boolean
  action: (reason: string) => Promise<unknown>
}>(), { variant: 'default', size: 'md' })
const emit = defineEmits<{ done: [] }>()

const open = ref(false)
const reason = ref('')
const error = ref('')
const busy = ref(false)
const field = ref<HTMLTextAreaElement>()

async function show() {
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
</script>

<template>
  <button class="btn" :class="[variant !== 'default' && variant, size === 'sm' && 'sm']" :disabled="disabled"
    :title="disabled ? disabledReason : undefined" @click="show"><slot name="icon" />{{ label }}</button>
  <Teleport to="body">
    <div v-if="open" class="scrim" @click.self="open = false" @keydown.esc="open = false">
      <form class="dialog panel" role="dialog" aria-modal="true" :aria-label="title ?? label" @submit.prevent="submit">
        <h2>{{ title ?? label }}</h2>
        <p v-if="description" class="muted">{{ description }}</p>
        <slot />
        <label class="field"><span>{{ t.common.reason }}<template v-if="!reasonOptional"> *</template></span>
          <textarea ref="field" v-model="reason" class="textarea" data-testid="audit-reason" /></label>
        <div v-if="error" class="badge tone-error err" role="alert">{{ error }}</div>
        <div class="row end">
          <button type="button" class="btn" @click="open = false">{{ t.common.cancel }}</button>
          <button type="submit" class="btn" :class="variant === 'danger' ? 'danger' : 'primary'" :disabled="busy" data-testid="audit-confirm">{{ confirmLabel ?? label }}</button>
        </div>
      </form>
    </div>
  </Teleport>
</template>

<style scoped>
.scrim { position: fixed; inset: 0; z-index: 150; display: grid; place-items: center; background: rgb(0 0 0 / 0.4); }
.dialog { width: min(var(--size-dialog), 92vw); padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-3); box-shadow: 0 16px 48px rgb(0 0 0 / 0.3); }
.end { justify-content: flex-end; }
.err { height: auto; padding: var(--space-2); white-space: normal; }
</style>
