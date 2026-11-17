<script setup lang="ts">
// One assistant answer (plan 3.6): tool activity line, streamed or final text with citations, notes, feedback, hand-offs.
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ChevronRight, ChevronDown, ThumbsUp, ThumbsDown, CircleHelp, Flag, Loader2, AlertCircle, Bot } from 'lucide-vue-next'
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

const uncited = computed(() => props.done && !props.done.citation_ok)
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
  <div class="answer" data-testid="answer">
    <div class="who row"><span class="bot"><Bot class="ico" /></span><span class="label">Storyteller</span>
      <span v-if="at" class="caption">{{ formatDate(at, true) }}</span>
      <Loader2 v-if="running" class="ico spin" aria-label="Answering" />
    </div>

    <div v-if="tools.length || checking" class="activity">
      <button class="btn link sm" :aria-expanded="showTools" data-testid="activity" @click="showTools = !showTools">
        <component :is="showTools ? ChevronDown : ChevronRight" class="ico" />{{ summary || 'Working' }}<template v-if="checking">{{ summary ? ' · ' : '' }}Checking numbers and sentences…</template>
      </button>
      <ul v-if="showTools" class="tools">
        <li v-for="(tl, i) in tools" :key="tl.id ?? i" :class="{ bad: tl.ok === false }">
          <code>{{ tl.name }}</code> <span class="caption">{{ JSON.stringify(tl.input ?? {}) }}</span>
        </li>
      </ul>
    </div>

    <div v-if="running && !text" class="caption thinking">Thinking…</div>
    <CitedText v-if="text" :text="text" :citations="done?.citations" :consistency="done?.consistency" :facts="facts"
      :owner="done?.turn_id" from="chat answer" />

    <div v-if="error" class="badge tone-error err" role="alert"><AlertCircle />{{ error }}</div>
    <div v-if="done?.removed?.length" class="note caption">
      Removed {{ done.removed.length }} sentence(s) with unapproved claims:
      <span v-for="r in done.removed" :key="r.claim" :title="r.sentence"> {{ r.claim }} ({{ r.reason }})</span>
    </div>
    <div v-if="uncited" class="note caption" data-testid="uncited-note"><CircleHelp class="ico" />Numbers in grey are not verified against a source.</div>
    <div v-if="flagged" class="note caption" data-testid="flag-note"><Flag class="ico" />Underlined sentences were flagged by the sentence checks. Hover or click the flag for the reason.</div>

    <div v-if="done" class="actions row">
      <button class="btn link icon" :class="{ on: vote === 'up' }" aria-label="Helpful" @click="feedback('up')"><ThumbsUp class="ico" /></button>
      <button class="btn link icon" :class="{ on: vote === 'down' }" aria-label="Not helpful" @click="feedback('down')"><ThumbsDown class="ico" /></button>
      <button v-if="session.can('narrative')" class="btn link" @click="toNarrative">Turn into narrative</button>
      <button class="btn link" disabled title="Not available yet: the API has no endpoint to create an issue">Open as issue</button>
    </div>
    <form v-if="commentOpen" class="row comment" @submit.prevent="feedback('down', true)">
      <input v-model="comment" class="input grow" placeholder="What was wrong? (optional)" aria-label="Feedback comment">
      <button class="btn sm" type="submit">Send</button>
      <button class="btn link sm" type="button" @click="commentOpen = false">Skip</button>
    </form>
  </div>
</template>

<style scoped>
.answer { display: flex; flex-direction: column; gap: var(--space-2); }
.who { gap: var(--space-2); }
.bot { width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; background: var(--action-subtle); color: var(--text-link); }
.ico { width: 14px; height: 14px; flex: none; }
.activity .btn { color: var(--text-secondary); font-weight: var(--font-weight-regular); }
.tools { margin: 0; padding: var(--space-2) var(--space-4); font-size: var(--font-size-xs); background: var(--bg-muted); border-radius: var(--radius-sm); list-style: none; }
.tools li { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tools li.bad code { color: var(--status-error-fg); }
.note { display: flex; gap: var(--space-2); align-items: center; }
.actions { gap: var(--space-3); }
.actions .on { color: var(--action-primary); }
.thinking { font-style: italic; }
.err { height: auto; padding: var(--space-2); white-space: normal; }
.comment .grow { flex: 1; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
