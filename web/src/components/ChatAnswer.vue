<script setup lang="ts">
// One assistant answer (plan 3.6), ST / Chat / AssistantMessage (done · streaming): header (avatar, "Storyteller",
// time or "answering…"), ST / Chat / ActivityLine (collapsed · expanded · repairing), the text with citation chips,
// the "not verified" note, and the footer (thumbs, "Turn into narrative", "Open as issue").
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ChevronRight, ChevronDown, ThumbsUp, ThumbsDown, CircleHelp, Loader2, AlertCircle, BotMessageSquare } from 'lucide-vue-next'
import type { DoneEvent, FactRef } from '@/api/types'
import { post } from '@/api/client'
import { activitySummary } from '@/lib/chat'
import { formatDate } from '@/lib/format'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import CitedText from './CitedText.vue'

export interface ToolActivity { id?: string; name: string; input?: unknown; ok?: boolean; preview?: string }

const props = defineProps<{
  text: string
  done?: DoneEvent | null
  facts?: Record<string, FactRef> | null
  tools: ToolActivity[]
  running?: boolean
  checking?: boolean
  error?: string | null
  at?: string
  projectId?: string | null
}>()

const session = useSession()
const ui = useUi()
const router = useRouter()
// open by default for engineers and auditors (plan 3.6)
const showTools = ref(['engineer', 'auditor'].includes(session.user?.role ?? ''))
const summary = computed(() => activitySummary(props.tools))
const vote = ref<'up' | 'down' | null>(null)
const comment = ref('')
const commentOpen = ref(false)
const cited = ref<InstanceType<typeof CitedText>>()

const uncited = computed(() => (props.done && !props.done.citation_ok) || !!cited.value?.hasUnverified)
const flagged = computed(() => props.done && !props.done.consistency_ok)

async function feedback(kind: 'up' | 'down', withComment = false) {
  if (!props.done?.turn_id) return
  try {
    await post('/chat/feedback', { message_id: props.done.turn_id, kind, comment: withComment ? comment.value : undefined })
    vote.value = kind
    if (withComment) { commentOpen.value = false; ui.toast('success', 'Feedback saved') }
    else if (kind === 'down') commentOpen.value = true
  } catch (e) { ui.fail(e) }
}

function toNarrative() {
  router.push({ name: 'narratives', query: { new: '1', request: props.done?.text.replace(/\{\{[^}]+\}\}|\[[^\]]+\]/g, '').slice(0, 600),
    ...(props.projectId ? { project: props.projectId } : {}) } })
}
</script>

<template>
  <div class="answer" data-testid="answer" :data-flagged="flagged ? 'true' : undefined">
    <div class="who">
      <span class="avatar" aria-hidden="true"><BotMessageSquare /></span>
      <span class="label">Storyteller</span>
      <span class="caption">{{ running && !done ? 'answering…' : at ? formatDate(at, true) : '' }}</span>
    </div>

    <!-- ST / Chat / ActivityLine: grey pill; spinner while the answer is checked and repaired -->
    <div v-if="tools.length || checking || (running && !text)" class="activity">
      <button type="button" class="pill" :aria-expanded="showTools" data-testid="activity" @click="showTools = !showTools">
        <Loader2 v-if="checking || (running && !summary)" class="ico spin" aria-hidden="true" />
        <component :is="showTools ? ChevronDown : ChevronRight" v-else class="ico" aria-hidden="true" />
        <span>{{ checking ? 'Checking numbers and sentences…' : summary || 'Working…' }}</span>
      </button>
      <ul v-if="showTools && tools.length" class="tools">
        <li v-for="(tl, i) in tools" :key="tl.id ?? i" :class="{ bad: tl.ok === false }">
          <code>{{ tl.name }}</code> <span>{{ JSON.stringify(tl.input ?? {}) }}</span>
        </li>
      </ul>
    </div>

    <CitedText v-if="text" ref="cited" class="text" :text="text" :citations="done?.citations" :consistency="done?.consistency" :facts="facts"
      :owner="done?.turn_id" from="chat answer" />

    <div v-if="error" class="err" role="alert"><AlertCircle class="ico" />{{ error }}</div>
    <div v-if="done?.removed?.length" class="note">
      Removed {{ done.removed.length }} sentence(s) with unapproved claims:
      <span v-for="r in done.removed" :key="r.claim" :title="r.sentence"> {{ r.claim }} ({{ r.reason }})</span>
    </div>
    <div v-if="uncited && done" class="note" data-testid="uncited-note"><CircleHelp class="ico" aria-hidden="true" />Numbers in grey are not verified against a source.</div>

    <div v-if="done" class="actions">
      <button class="icon-btn" :class="{ on: vote === 'up' }" aria-label="Helpful" title="Helpful" @click="feedback('up')"><ThumbsUp /></button>
      <button class="icon-btn" :class="{ on: vote === 'down' }" aria-label="Not helpful" title="Not helpful" @click="feedback('down')"><ThumbsDown /></button>
      <button v-if="session.can('narrative')" class="btn ghost" @click="toNarrative">Turn into narrative</button>
      <button class="btn ghost" disabled title="Not available yet: the API has no endpoint to create an issue">Open as issue</button>
    </div>
    <form v-if="commentOpen" class="comment" @submit.prevent="feedback('down', true)">
      <input v-model="comment" class="input grow" placeholder="What was wrong? (optional)" aria-label="Feedback comment">
      <button class="btn" type="submit">Send</button>
      <button class="btn ghost" type="button" @click="commentOpen = false">Skip</button>
    </form>
  </div>
</template>

<style scoped>
/* AssistantMessage: column, gap 10 */
.answer { display: flex; flex-direction: column; gap: 10px; }
.who { display: flex; align-items: center; gap: var(--space-2); }
.avatar { width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; flex: none; background: var(--status-info-bg); color: var(--status-info-fg); }
.avatar svg { width: 16px; height: 16px; }
.ico { width: 14px; height: 14px; flex: none; }
/* ActivityLine summary: bg.muted, radius 4, padding 4 8, gap 6, 12 px text.secondary */
.activity { display: flex; flex-direction: column; gap: var(--space-1); align-items: flex-start; }
.pill {
  display: inline-flex; align-items: center; gap: 6px; padding: var(--space-1) var(--space-2); max-width: 100%;
  font: inherit; font-size: var(--font-size-xs); line-height: 16px; color: var(--text-secondary);
  background: var(--bg-muted); border: 0; border-radius: var(--radius-sm); cursor: pointer; text-align: left;
}
.pill:focus-visible { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: 0; }
.tools { margin: 0; padding: 0 28px; list-style: none; display: flex; flex-direction: column; gap: 2px; font-size: var(--font-size-xs); color: var(--text-tertiary); }
.tools li { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tools code { color: var(--text-secondary); }
.tools li.bad code { color: var(--status-error-fg); }
.text { font-size: var(--font-size-md); line-height: 1.75; }
/* note: question icon 14 + 12 px text.tertiary */
.note { display: flex; gap: 6px; align-items: center; font-size: var(--font-size-xs); line-height: 1.33; color: var(--text-tertiary); flex-wrap: wrap; }
.err { display: flex; gap: 6px; align-items: center; padding: var(--space-2) var(--space-3); border: 1px solid var(--status-error-border); background: var(--status-error-bg); color: var(--status-error-fg); border-radius: var(--radius-sm); }
/* footer: icon buttons and ghost buttons, gap 4 */
.actions { display: flex; align-items: center; gap: var(--space-1); }
.comment { display: flex; gap: var(--space-2); align-items: center; }
.comment .grow { flex: 1; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .spin { animation: none; } }
</style>
