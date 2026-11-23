<script setup lang="ts">
// Help drawer (top bar "?", or the ? key): a panel at the right below the top bar, over the content like the evidence
// panel. Tabs: This page (purpose, steps, next pages, the terms it uses, what the current role may not do), Workflow
// (the stages of the sidebar), Reading rules (how numbers, status and flags are shown) and Glossary & shortcuts.
// The API has no help content; the text lives in lib/guide.ts.
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { X, ArrowRight, Lock, RotateCcw } from 'lucide-vue-next'
import { GUIDES, GLOSSARY, SHORTCUTS, STAGES } from '@/lib/guide'
import { resetTips } from '@/lib/tips'
import { useSession } from '@/stores/session'
import { useUi, type HelpTab } from '@/stores/ui'
import { t } from '@/strings'

const route = useRoute()
const ui = useUi()
const session = useSession()
const panel = ref<HTMLElement>()

// the project overview is the overview route with ?project=
const pageKey = computed(() => (route.name === 'overview' && route.query.project ? 'project' : String(route.name ?? '')))
const guide = computed(() => GUIDES[pageKey.value])
const blocked = computed(() => (guide.value?.actions ?? []).filter(a => !session.can(a.perm)))
const TABS: [HelpTab, string][] = [['page', 'This page'], ['workflow', 'Workflow'], ['reading', 'Reading'], ['glossary', 'Glossary & keys']]
const navLabel = (name: string) => (t.nav as Record<string, string>)[name] ?? GUIDES[name]?.title ?? name
const scope = computed(() => (typeof route.query.project === 'string' ? { project: route.query.project } : {}))

const filter = ref('')
const terms = computed(() => Object.entries(GLOSSARY)
  .filter(([k, v]) => !filter.value || (k + v).toLowerCase().includes(filter.value.toLowerCase()))
  .sort(([a], [b]) => a.localeCompare(b)))

const tipsReset = ref(false)
function showTipsAgain() { if (session.user) resetTips(session.user.id); tipsReset.value = true }

watch(() => ui.helpOpen, async o => { if (o) { tipsReset.value = false; await nextTick(); panel.value?.focus() } })
function onTabKey(e: KeyboardEvent) {
  const i = TABS.findIndex(([k]) => k === ui.helpTab)
  if (e.key === 'ArrowRight') ui.helpTab = TABS[(i + 1) % TABS.length][0]
  else if (e.key === 'ArrowLeft') ui.helpTab = TABS[(i + TABS.length - 1) % TABS.length][0]
}
</script>

<template>
  <Transition name="drawer">
    <aside v-if="ui.helpOpen" ref="panel" class="help-drawer" role="dialog" aria-label="Help" tabindex="-1" data-testid="help-drawer"
      @keydown.escape.stop="ui.helpOpen = false">
      <header class="hd">
        <span class="card-title">Help</span>
        <button type="button" class="icon-btn" aria-label="Close help" title="Close (Esc)" @click="ui.helpOpen = false"><X /></button>
      </header>
      <div class="tabs" role="tablist" aria-label="Help topics" @keydown="onTabKey">
        <button v-for="[k, l] in TABS" :key="k" role="tab" :aria-selected="ui.helpTab === k" :tabindex="ui.helpTab === k ? 0 : -1"
          :data-testid="`help-tab-${k}`" @click="ui.helpTab = k">{{ l }}</button>
      </div>

      <div class="body">
        <!-- This page -->
        <section v-if="ui.helpTab === 'page'" data-testid="help-page">
          <template v-if="guide">
            <h2>{{ guide.title }}</h2>
            <p class="purpose">{{ guide.purpose }}</p>
            <h3 class="section-label">What you do here</h3>
            <ol class="steps"><li v-for="s in guide.steps" :key="s">{{ s }}</li></ol>
            <template v-if="blocked.length">
              <h3 class="section-label">Your role</h3>
              <p class="role-note" data-testid="help-role"><Lock aria-hidden="true" />
                <span>As {{ t.roles[session.user?.role ?? ''] ?? 'this role' }} you can read everything here but may not
                  {{ blocked.map(b => b.label).join(', ') }}.</span></p>
            </template>
            <template v-if="guide.terms?.length">
              <h3 class="section-label">Terms on this page</h3>
              <dl class="terms">
                <template v-for="term in guide.terms" :key="term"><dt>{{ term }}</dt><dd>{{ GLOSSARY[term] }}</dd></template>
              </dl>
            </template>
            <template v-if="guide.next?.length">
              <h3 class="section-label">Next</h3>
              <ul class="next">
                <li v-for="n in guide.next" :key="n.to">
                  <RouterLink :to="{ name: n.to, query: scope }" @click="ui.helpOpen = false">{{ n.label }}<ArrowRight aria-hidden="true" /></RouterLink>
                </li>
              </ul>
            </template>
          </template>
          <p v-else class="muted">No guide for this page yet. See the Workflow tab for how the pages fit together.</p>
        </section>

        <!-- Workflow -->
        <section v-else-if="ui.helpTab === 'workflow'" data-testid="help-workflow">
          <p class="purpose">Storyteller turns documents into figures you can defend. Work moves through four stages; the sidebar is grouped the same way.
            Start on the <RouterLink :to="{ name: 'overview', query: scope }" @click="ui.helpOpen = false">Overview</RouterLink> to see where work is waiting.</p>
          <ol class="stages">
            <li v-for="(s, i) in STAGES" :key="s.key" class="stage">
              <span class="num" aria-hidden="true">{{ i + 1 }}</span>
              <div>
                <div class="label">{{ s.label }}</div>
                <p class="muted">{{ s.blurb }}</p>
                <div class="row">
                  <RouterLink v-for="p in s.pages" :key="p" class="btn sm" :to="{ name: p, query: scope }" @click="ui.helpOpen = false">{{ navLabel(p) }}</RouterLink>
                </div>
              </div>
            </li>
          </ol>
          <p class="caption">The project switcher at the top left sets the scope of every page. Every decision needs a reason and is written to the
            <RouterLink :to="{ name: 'audit' }" @click="ui.helpOpen = false">audit log</RouterLink>.</p>
        </section>

        <!-- Reading rules (the former help popover) -->
        <section v-else-if="ui.helpTab === 'reading'" data-testid="help-reading">
          <ul class="rules">
            <li>Every number is a chip: click it to see where it comes from. Grey numbers are not verified against a source.</li>
            <li>Status is shown with an icon and a word (current, superseded, stale, what-if, assumption), never by colour alone. Hover a status for its meaning.</li>
            <li>A dotted underline with a flag marks a sentence that failed a consistency check; hover the flag for the reason.</li>
            <li>The project switcher sets the scope of every list. Project figures are kept apart from company-level figures.</li>
            <li>Every decision (override, approval, member change) needs a reason and is written to the audit log.</li>
            <li>A counter next to a sidebar item is work waiting in the current scope: open issues, stale calculations, requests asked of you, claims and narratives waiting for approval.</li>
          </ul>
        </section>

        <!-- Glossary & shortcuts -->
        <section v-else data-testid="help-glossary">
          <h3 class="section-label">Keyboard shortcuts</h3>
          <dl class="keys">
            <template v-for="[k, d] in SHORTCUTS" :key="k"><dt><kbd class="kbd">{{ k }}</kbd></dt><dd>{{ d }}</dd></template>
          </dl>
          <h3 class="section-label">Glossary</h3>
          <label class="fb-search glossary-search"><input v-model="filter" type="search" placeholder="Filter terms" aria-label="Filter glossary terms"></label>
          <dl class="terms">
            <template v-for="[k, v] in terms" :key="k"><dt>{{ k }}</dt><dd>{{ v }}</dd></template>
          </dl>
        </section>
      </div>
      <footer class="ft">
        <button type="button" class="btn link sm" data-testid="tips-reset" @click="showTipsAgain"><RotateCcw aria-hidden="true" />Show page tips again</button>
        <span v-if="tipsReset" class="caption" role="status">Tips will show again on each page.</span>
      </footer>
    </aside>
  </Transition>
</template>

<style scoped>
.help-drawer {
  position: fixed; top: calc(var(--size-topbar) + env(safe-area-inset-top, 0px)); right: 0; bottom: 0; z-index: 95;
  width: min(420px, 100vw); display: flex; flex-direction: column; outline: none;
  background: var(--bg-surface); border-left: 1px solid var(--border-subtle); box-shadow: -8px 0 24px rgb(0 0 0 / 0.16);
}
.hd { display: flex; align-items: center; justify-content: space-between; padding: var(--space-3) var(--space-4) 0; }
.tabs { padding: 0 var(--space-4); margin-bottom: 0; }
.body { flex: 1; overflow: auto; padding: var(--space-4); }
.ft { display: flex; align-items: center; gap: var(--space-2); padding: var(--space-2) var(--space-4); border-top: 1px solid var(--border-subtle); }
h2 { margin-bottom: var(--space-1); }
h3.section-label { margin: var(--space-4) 0 var(--space-2); }
.purpose { color: var(--text-secondary); }
.steps, .rules { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: var(--space-2); }
.rules { color: var(--text-secondary); }
.role-note { display: flex; gap: var(--space-2); align-items: flex-start; padding: var(--space-2) var(--space-3); margin: 0;
  background: var(--bg-muted); border-radius: var(--radius-sm); color: var(--text-secondary); }
.role-note svg { width: 14px; height: 14px; flex: none; margin-top: 3px; }
.terms { margin: 0; display: grid; grid-template-columns: 1fr; gap: 2px; }
.terms dt { font-weight: var(--font-weight-semibold); margin-top: var(--space-2); }
.terms dd { margin: 0; color: var(--text-secondary); }
.next { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-1); }
.next a { display: inline-flex; align-items: center; gap: 6px; }
.next svg { width: 14px; height: 14px; }
.stages { list-style: none; margin: var(--space-3) 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-4); }
.stage { display: flex; gap: var(--space-3); }
.stage p { margin: 2px 0 var(--space-2); }
.num { width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; flex: none;
  font-size: var(--font-size-xs); font-weight: var(--font-weight-semibold); background: var(--action-primary); color: var(--text-on-action); }
.keys { margin: 0; display: grid; grid-template-columns: auto 1fr; gap: var(--space-2) var(--space-3); align-items: baseline; }
.keys dd { margin: 0; color: var(--text-secondary); }
.glossary-search { width: 100%; margin-bottom: var(--space-2); }
.drawer-enter-active, .drawer-leave-active { transition: transform 0.18s ease-out; }
.drawer-enter-from, .drawer-leave-to { transform: translateX(100%); }
@media (prefers-reduced-motion: reduce) { .drawer-enter-active, .drawer-leave-active { transition: none; } }
</style>
