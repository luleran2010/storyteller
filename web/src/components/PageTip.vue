<script setup lang="ts">
// First-visit tip above a page (AppShell): what the page is for, and what the current role may not do there.
// "Got it" hides it for this page, "Hide all tips" for every page; the help drawer can show them again.
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { Lightbulb, X } from 'lucide-vue-next'
import { GUIDES } from '@/lib/guide'
import { dismissAllTips, dismissTip, tipSeen, tipsVersion } from '@/lib/tips'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'

const route = useRoute()
const session = useSession()
const ui = useUi()

const page = computed(() => (route.name === 'overview' && route.query.project ? 'project' : String(route.name ?? '')))
const guide = computed(() => GUIDES[page.value])
const blocked = computed(() => (guide.value?.actions ?? []).filter(a => !session.can(a.perm)).map(a => a.label))
const show = computed(() => {
  void tipsVersion.value
  return !!guide.value && !!session.user && !tipSeen(session.user.id, page.value)
})
function gotIt() { if (session.user) dismissTip(session.user.id, page.value) }
function hideAll() { if (session.user) dismissAllTips(session.user.id, Object.keys(GUIDES)) }
function more() { ui.openHelp('page'); gotIt() }
</script>

<template>
  <div v-if="show && guide" class="page-tip" role="note" aria-label="Page tip" data-testid="page-tip">
    <Lightbulb class="bulb" aria-hidden="true" />
    <div class="txt">
      <span class="label">{{ guide.title }}:</span> {{ guide.purpose }}
      <span v-if="blocked.length" class="role"> Your role may read this page but not {{ blocked.join(', ') }}.</span>
    </div>
    <div class="acts">
      <button type="button" class="btn sm ghost" data-testid="page-tip-more" @click="more">How this page works</button>
      <button type="button" class="btn sm" data-testid="page-tip-ok" @click="gotIt">Got it</button>
      <button type="button" class="icon-btn" aria-label="Hide all page tips" title="Hide all page tips" data-testid="page-tip-hide-all" @click="hideAll"><X /></button>
    </div>
  </div>
</template>

<style scoped>
.page-tip {
  display: flex; align-items: center; gap: var(--space-3); margin: var(--space-4) var(--space-8) 0; max-width: calc(1216px - 2 * var(--space-8));
  padding: var(--space-2) var(--space-2) var(--space-2) var(--space-3);
  background: var(--status-info-bg); color: var(--status-info-fg); border: 1px solid var(--status-info-border); border-radius: var(--radius-md);
}
.bulb { width: 16px; height: 16px; flex: none; }
.txt { flex: 1; min-width: 0; color: var(--text-primary); }
.role { color: var(--text-secondary); }
.acts { display: flex; align-items: center; gap: var(--space-1); flex: none; }
@media (max-width: 900px) { .page-tip { flex-wrap: wrap; margin-inline: var(--space-4); } }
</style>
