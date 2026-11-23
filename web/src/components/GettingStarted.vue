<script setup lang="ts">
// Getting started (Overview, all projects): the next steps for the signed-in role, from the same counts as the sidebar
// (useNavBadges), each linking to the filtered list. A step with nothing waiting is shown done. Hidden per user with
// the close button; "Show page tips again" in the help drawer brings it back (lib/tips.ts, key "getting-started").
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { CheckCircle2, ArrowRight, X } from 'lucide-vue-next'
import type { RouteLocationRaw } from 'vue-router'
import { get } from '@/api/client'
import type { NarrativeRow } from '@/api/types'
import { useNavBadges } from '@/composables/useNavBadges'
import { dismissTip, tipSeen, tipsVersion } from '@/lib/tips'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { t } from '@/strings'

const KEY = 'getting-started'
const session = useSession()
const ui = useUi()
const badges = useNavBadges()
const narratives = useQuery({ queryKey: ['narratives', ''], queryFn: () => get<NarrativeRow[]>('/narratives', {}) })

interface Step { key: string; title: string; detail: string; to: RouteLocationRaw; count?: number; done?: boolean }
const n = (k: string) => badges.value[k]?.count ?? 0

const steps = computed<Step[]>(() => {
  const role = session.user?.role
  const out: Step[] = []
  const issues: Step = { key: 'issues', title: 'Settle open data issues', to: { name: 'issues', query: { headline: '1' } }, count: n('issues'), done: !n('issues'),
    detail: 'Start with the ones that affect headline figures. Each decision needs a reason.' }
  const stale: Step = { key: 'calcs', title: 'Recompute stale calculations', to: { name: 'calcs', query: { status: 'stale' } }, count: n('calcs'), done: !n('calcs'),
    detail: 'Your decisions and new documents change inputs; recompute so the figures are current.' }
  const requests: Step = { key: 'requests', title: 'Answer requests asked of you', to: { name: 'requests' }, count: n('requests'), done: !n('requests'),
    detail: 'Colleagues are waiting for values their calculations need.' }
  if (role === 'head') {
    out.push({ key: 'claims', title: 'Decide pending claims', to: { name: 'claims', query: { status: 'pending' } }, count: n('claims'), done: !n('claims'),
      detail: 'Only approved claims may appear in narratives and chat answers.' })
    out.push({ key: 'narratives', title: 'Review narratives', to: { name: 'narratives', query: { status: 'in_review' } }, count: n('narratives'), done: !n('narratives'),
      detail: 'Approve them, or request changes with a comment.' })
    out.push(issues, requests)
  } else if (role === 'auditor') {
    out.push({ key: 'audit', title: 'Read the audit log', to: { name: 'audit' }, detail: 'Every human decision with who, when, what and why; export it as CSV.' })
    out.push({ key: 'evidence', title: 'Trace a figure to its source', to: { name: 'calcs' }, detail: 'Open a calculation and click any number to see its evidence.' })
    out.push({ key: 'resolved', title: 'Check resolved data issues', to: { name: 'issues', query: { status: 'resolved' } }, detail: 'See which value was chosen and why.' })
  } else if (role === 'admin') {
    out.push({ key: 'settings', title: 'Review the workspace settings', to: { name: 'settings' }, detail: 'Source rules, plausibility ranges, the lexicon and the model.' })
    out.push({ key: 'audit', title: 'Read the audit log', to: { name: 'audit' }, detail: 'Every human decision with who, when, what and why.' })
  } else {
    if (session.can('override')) out.push(issues)
    out.push(stale, requests)
    if (session.can('narrative')) {
      const has = (narratives.data.value ?? []).length
      out.push({ key: 'narrative', title: 'Write a narrative', to: { name: 'narratives', query: has ? {} : { new: '1' } }, done: has > 0,
        detail: 'Turn traced figures and approved claims into text for a customer, a report or management.' })
    }
  }
  return out
})
const tracked = computed(() => steps.value.filter(s => s.done !== undefined))
const doneCount = computed(() => tracked.value.filter(s => s.done).length)
const show = computed(() => { void tipsVersion.value; return !!session.user && !tipSeen(session.user.id, KEY) })
function hide() { if (session.user) dismissTip(session.user.id, KEY) }
</script>

<template>
  <section v-if="show" class="gs" aria-labelledby="gs-title" data-testid="getting-started">
    <div class="head">
      <h2 id="gs-title" class="card-title">Getting started</h2>
      <span class="caption">as {{ t.roles[session.user?.role ?? ''] }}</span>
      <span v-if="tracked.length" class="progress caption" data-testid="gs-progress">{{ doneCount }} of {{ tracked.length }} clear</span>
      <span class="spacer" />
      <button type="button" class="btn link sm" @click="ui.openHelp('workflow')">How Storyteller works</button>
      <button type="button" class="icon-btn" aria-label="Hide getting started" title="Hide (bring it back from Help)" data-testid="gs-hide" @click="hide"><X /></button>
    </div>
    <ol class="steps">
      <li v-for="(s, i) in steps" :key="s.key" class="step" :class="{ done: s.done }" :data-testid="`gs-${s.key}`">
        <span class="marker" aria-hidden="true"><CheckCircle2 v-if="s.done" /><template v-else>{{ i + 1 }}</template></span>
        <RouterLink class="body" :to="s.to">
          <span class="title">{{ s.title }}<span v-if="s.count" class="count">{{ s.count }}</span>
            <span v-if="s.done" class="sr-only"> (nothing waiting)</span></span>
          <span class="detail">{{ s.done ? 'Nothing waiting.' : s.detail }}</span>
        </RouterLink>
        <ArrowRight class="go" aria-hidden="true" />
      </li>
    </ol>
  </section>
</template>

<style scoped>
.gs { background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); padding: 14px var(--space-4); margin-bottom: var(--space-6); }
.head { display: flex; align-items: center; gap: var(--space-2); margin-bottom: var(--space-3); flex-wrap: wrap; }
.progress { padding: 2px 8px; border-radius: 999px; background: var(--bg-muted); color: var(--text-secondary); }
.steps { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: var(--space-2); }
.step { position: relative; display: flex; gap: var(--space-3); align-items: flex-start; padding: var(--space-3); border: 1px solid var(--border-subtle); border-radius: var(--radius-sm); }
.step:hover { background: var(--bg-muted); }
.step:focus-within { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: -1px; }
.marker {
  width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; flex: none;
  font-size: var(--font-size-xs); font-weight: var(--font-weight-semibold);
  background: var(--action-primary); color: var(--text-on-action);
}
.marker svg { width: 14px; height: 14px; }
.step.done .marker { background: var(--status-success-bg); color: var(--status-success-fg); border: 1px solid var(--status-success-border); }
.body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; color: var(--text-primary); text-decoration: none; outline: none; }
/* the whole card is the link's hit area */
.body::after { content: ''; position: absolute; inset: 0; }
.title { font-weight: var(--font-weight-semibold); display: flex; align-items: center; gap: var(--space-2); }
.step.done .title { color: var(--text-secondary); }
.count { min-width: 20px; height: 18px; padding: 0 6px; border-radius: 999px; display: inline-grid; place-items: center;
  font-size: var(--font-size-xs); background: var(--status-warning-bg); color: var(--status-warning-fg); }
.detail { font-size: var(--font-size-xs); color: var(--text-tertiary); }
.go { width: 14px; height: 14px; color: var(--icon-default); flex: none; margin-top: 4px; }
</style>
